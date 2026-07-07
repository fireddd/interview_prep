"""
Exercise — Module 6: Weak References
======================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_module_6.py
    4. Solutions are at the bottom — try before peeking!

=============================================================================
QUIZ (7 Multiple Choice Questions)
=============================================================================

Q1: What does a weak reference do differently from a normal reference?
    a) It copies the object
    b) It does not increase the reference count
    c) It freezes the object to prevent mutation
    d) It moves the object to a different memory region

Q2: What does wr() return if the referenced object has been garbage collected?
    a) 0
    b) An empty string
    c) None
    d) Raises ReferenceError

Q3: Which of these objects CANNOT have a weak reference?
    a) A user-defined class instance
    b) A lambda function
    c) A plain int like 42
    d) A set()

Q4: What is the main advantage of weakref.finalize over __del__?
    a) finalize is faster
    b) finalize is guaranteed to run even for cyclic objects
    c) finalize can resurrect objects
    d) finalize prevents garbage collection

Q5: In a WeakValueDictionary, when is an entry automatically removed?
    a) When the key is deleted
    b) When the value object is garbage collected
    c) After a fixed timeout
    d) When the dictionary reaches a size limit

Q6: What is the Java equivalent closest to weakref.WeakValueDictionary?
    a) java.util.HashMap
    b) java.util.WeakHashMap (but note: WeakHashMap has weak KEYS)
    c) java.util.concurrent.ConcurrentHashMap
    d) java.util.TreeMap

Q7: What does weakref.proxy raise when the underlying object is dead?
    a) ValueError
    b) AttributeError
    c) ReferenceError
    d) TypeError

Answers: Q1=b, Q2=c, Q3=c, Q4=b, Q5=b, Q6=b, Q7=c

=============================================================================
EXERCISES
=============================================================================
"""

import weakref
import gc


# ---------------------------------------------------------------------------
# Exercise 1: Implement an LRU-like cache using WeakValueDictionary
# ---------------------------------------------------------------------------

class WeakCache:
    """TODO: Implement a cache backed by WeakValueDictionary.

    - get(key): Return the cached object, or None if evicted/missing.
    - put(key, value): Store the value in the cache.
    - size property: Return number of currently alive entries.
    - hit_count / miss_count: Track cache hits and misses in get().
    """

    def __init__(self):
        pass

    def get(self, key):
        pass

    def put(self, key, value):
        pass

    @property
    def size(self):
        pass


# ---------------------------------------------------------------------------
# Exercise 2: Observer pattern with automatic cleanup using WeakSet
# ---------------------------------------------------------------------------

class EventBus:
    """TODO: Implement a multi-channel event bus.

    - subscribe(channel, observer): Register observer for a channel.
      Use WeakSet so dead observers are auto-removed.
    - publish(channel, message): Call observer.on_message(channel, message)
      for all alive observers on that channel.
    - subscriber_count(channel): Return number of alive subscribers.
    """

    def __init__(self):
        pass

    def subscribe(self, channel: str, observer):
        pass

    def publish(self, channel: str, message: str):
        pass

    def subscriber_count(self, channel: str) -> int:
        pass


class Subscriber:
    """An observer that records messages it receives."""

    def __init__(self, name: str):
        self.name = name
        self.received = []

    def on_message(self, channel: str, message: str):
        self.received.append((channel, message))


# ---------------------------------------------------------------------------
# Exercise 3: Metadata attachment with WeakKeyDictionary
# ---------------------------------------------------------------------------

class MetadataRegistry:
    """TODO: Attach metadata to arbitrary objects without preventing GC.

    - attach(obj, **kwargs): Store keyword metadata for the object.
    - lookup(obj): Return the metadata dict, or None if the object is
      not registered (or was collected).
    - count property: Number of currently alive entries.

    Use WeakKeyDictionary so entries are removed when the key-object dies.
    """

    def __init__(self):
        pass

    def attach(self, obj, **kwargs):
        pass

    def lookup(self, obj):
        pass

    @property
    def count(self):
        pass


# ---------------------------------------------------------------------------
# Exercise 4: Resource cleanup with weakref.finalize
# ---------------------------------------------------------------------------

class TempResource:
    """A simulated temporary resource (e.g., temp file, connection)."""

    def __init__(self, name: str):
        self.name = name


class ResourceManager:
    """TODO: Manage TempResource lifecycle using weakref.finalize.

    - register(resource): Register a finalizer that calls _cleanup(name)
      when the resource is garbage collected. Track the finalizer.
    - active_count property: Number of resources whose finalizers are
      still alive (not yet triggered).
    - _cleanup(name): Class method or static function that records the
      name in the 'cleaned_up' list.

    Do NOT use __del__. Use weakref.finalize exclusively.
    """

    cleaned_up = []

    def __init__(self):
        pass

    def register(self, resource: TempResource):
        pass

    @property
    def active_count(self):
        pass


# ---------------------------------------------------------------------------
# Exercise 5: Bidirectional parent-child with weak back-references
# ---------------------------------------------------------------------------

class Node:
    """TODO: Implement a tree node with:
    - self.name: str
    - self.children: list of child Nodes (strong references)
    - self._parent_ref: weak reference to parent (or None for root)
    - parent property: dereferences the weak ref, returns Node or None
    - add_child(child): adds child to self.children, sets child's parent

    This structure must NOT create reference cycles that prevent
    immediate refcount-based collection.
    """

    def __init__(self, name: str):
        self.name = name
        self.children = []
        self._parent_ref = None

    @property
    def parent(self):
        pass

    def add_child(self, child: "Node"):
        pass

    def __repr__(self):
        parent_name = self.parent.name if self.parent else "None"
        return f"Node({self.name!r}, parent={parent_name})"


# =============================================================================
# SOLUTIONS
# =============================================================================


class WeakCacheSolution:
    def __init__(self):
        self._store = weakref.WeakValueDictionary()
        self.hit_count = 0
        self.miss_count = 0

    def get(self, key):
        value = self._store.get(key)
        if value is not None:
            self.hit_count += 1
        else:
            self.miss_count += 1
        return value

    def put(self, key, value):
        self._store[key] = value

    @property
    def size(self):
        return len(self._store)


class EventBusSolution:
    def __init__(self):
        self._channels: dict[str, weakref.WeakSet] = {}

    def subscribe(self, channel: str, observer):
        if channel not in self._channels:
            self._channels[channel] = weakref.WeakSet()
        self._channels[channel].add(observer)

    def publish(self, channel: str, message: str):
        if channel not in self._channels:
            return
        for observer in list(self._channels[channel]):
            observer.on_message(channel, message)

    def subscriber_count(self, channel: str) -> int:
        if channel not in self._channels:
            return 0
        return len(self._channels[channel])


class MetadataRegistrySolution:
    def __init__(self):
        self._data = weakref.WeakKeyDictionary()

    def attach(self, obj, **kwargs):
        existing = self._data.get(obj, {})
        existing.update(kwargs)
        self._data[obj] = existing

    def lookup(self, obj):
        return self._data.get(obj)

    @property
    def count(self):
        return len(self._data)


class ResourceManagerSolution:
    cleaned_up = []

    def __init__(self):
        self._finalizers = []

    @staticmethod
    def _cleanup(name):
        ResourceManagerSolution.cleaned_up.append(name)

    def register(self, resource: TempResource):
        fin = weakref.finalize(resource, ResourceManagerSolution._cleanup, resource.name)
        self._finalizers.append(fin)

    @property
    def active_count(self):
        return sum(1 for f in self._finalizers if f.alive)


class NodeSolution:
    def __init__(self, name: str):
        self.name = name
        self.children = []
        self._parent_ref = None

    @property
    def parent(self):
        if self._parent_ref is None:
            return None
        return self._parent_ref()

    def add_child(self, child: "NodeSolution"):
        child._parent_ref = weakref.ref(self)
        self.children.append(child)

    def __repr__(self):
        parent_name = self.parent.name if self.parent else "None"
        return f"Node({self.name!r}, parent={parent_name})"


# =============================================================================
# MAIN — Run Solutions
# =============================================================================

def _verify():
    """Deterministic self-checks for the reference solutions."""
    # --- Exercise 1: WeakValueDictionary cache drops collected values ---
    class Item:
        pass

    cache = WeakCacheSolution()
    obj = Item()
    cache.put("a", obj)
    assert cache.get("a") is obj
    assert cache.hit_count == 1
    assert cache.get("missing") is None
    assert cache.miss_count == 1
    del obj
    gc.collect()
    assert cache.get("a") is None, "collected value -> cache miss"

    # --- Exercise 2: WeakSet event bus auto-removes dead subscribers ---
    bus = EventBusSolution()
    s1, s2 = Subscriber("A"), Subscriber("B")
    bus.subscribe("ch", s1)
    bus.subscribe("ch", s2)
    assert bus.subscriber_count("ch") == 2
    bus.publish("ch", "msg")
    assert s1.received == [("ch", "msg")]
    del s2
    gc.collect()
    assert bus.subscriber_count("ch") == 1, "dead subscriber auto-removed"

    # --- Exercise 3: WeakKeyDictionary metadata drops when key dies ---
    reg = MetadataRegistrySolution()

    class W:
        pass

    w = W()
    reg.attach(w, color="red")
    reg.attach(w, size=5)
    assert reg.lookup(w) == {"color": "red", "size": 5}
    assert reg.count == 1
    del w
    gc.collect()
    assert reg.count == 0, "metadata removed when keyed object dies"

    # --- Exercise 4: weakref.finalize cleanup fires exactly on collection ---
    ResourceManagerSolution.cleaned_up.clear()
    mgr = ResourceManagerSolution()
    r = TempResource("res1")
    mgr.register(r)
    assert mgr.active_count == 1
    del r
    gc.collect()
    assert mgr.active_count == 0
    assert "res1" in ResourceManagerSolution.cleaned_up

    # --- Exercise 5: weak parent back-ref does not keep the parent alive ---
    root = NodeSolution("root")
    child = NodeSolution("c")
    root.add_child(child)
    assert child.parent is root
    assert child in root.children
    wr = weakref.ref(root)
    del root
    gc.collect()
    assert child.parent is None, "weak parent ref clears after parent freed"
    assert wr() is None


if __name__ == "__main__":
    print("=" * 70)
    print("Exercise Module 6 — Solutions")
    print("=" * 70)

    # --- Exercise 1: WeakCache ---
    print("\n--- Exercise 1: WeakCache ---")

    class CachedItem:
        def __init__(self, val):
            self.val = val
        def __repr__(self):
            return f"CachedItem({self.val})"

    cache = WeakCacheSolution()
    item_a = CachedItem("alpha")
    item_b = CachedItem("beta")

    cache.put("a", item_a)
    cache.put("b", item_b)
    print(f"  cache.get('a') = {cache.get('a')}")
    print(f"  cache.size = {cache.size}")
    print(f"  hits={cache.hit_count}, misses={cache.miss_count}")

    del item_a
    gc.collect()
    print(f"  After del item_a: cache.get('a') = {cache.get('a')}")
    print(f"  cache.size = {cache.size}")
    print(f"  hits={cache.hit_count}, misses={cache.miss_count}")

    # --- Exercise 2: EventBus ---
    print("\n--- Exercise 2: EventBus ---")
    bus = EventBusSolution()
    sub1 = Subscriber("Alice")
    sub2 = Subscriber("Bob")
    sub3 = Subscriber("Charlie")

    bus.subscribe("news", sub1)
    bus.subscribe("news", sub2)
    bus.subscribe("sports", sub2)
    bus.subscribe("sports", sub3)

    print(f"  news subscribers: {bus.subscriber_count('news')}")
    print(f"  sports subscribers: {bus.subscriber_count('sports')}")

    bus.publish("news", "Breaking: Python 4 announced!")
    print(f"  Alice received: {sub1.received}")
    print(f"  Bob received: {sub2.received}")

    del sub2
    gc.collect()
    print(f"  After del sub2:")
    print(f"  news subscribers: {bus.subscriber_count('news')}")
    print(f"  sports subscribers: {bus.subscriber_count('sports')}")

    bus.publish("sports", "Goal!")
    print(f"  Charlie received: {sub3.received}")

    # --- Exercise 3: MetadataRegistry ---
    print("\n--- Exercise 3: MetadataRegistry ---")

    class Widget:
        def __init__(self, wid):
            self.wid = wid
        def __repr__(self):
            return f"Widget({self.wid})"

    registry = MetadataRegistrySolution()
    w1 = Widget(1)
    w2 = Widget(2)

    registry.attach(w1, color="red", size=10)
    registry.attach(w2, color="blue")
    registry.attach(w1, priority="high")
    print(f"  w1 metadata: {registry.lookup(w1)}")
    print(f"  w2 metadata: {registry.lookup(w2)}")
    print(f"  count: {registry.count}")

    del w1
    gc.collect()
    print(f"  After del w1: count = {registry.count}")

    # --- Exercise 4: ResourceManager ---
    print("\n--- Exercise 4: ResourceManager ---")
    ResourceManagerSolution.cleaned_up.clear()
    mgr = ResourceManagerSolution()

    r1 = TempResource("conn_db")
    r2 = TempResource("tmpfile_1")
    r3 = TempResource("socket_80")

    mgr.register(r1)
    mgr.register(r2)
    mgr.register(r3)
    print(f"  Active resources: {mgr.active_count}")

    del r1, r2
    gc.collect()
    print(f"  After del r1, r2: active = {mgr.active_count}")
    print(f"  Cleaned up: {ResourceManagerSolution.cleaned_up}")

    del r3
    gc.collect()
    print(f"  After del r3: active = {mgr.active_count}")
    print(f"  Cleaned up: {ResourceManagerSolution.cleaned_up}")

    # --- Exercise 5: Node tree ---
    print("\n--- Exercise 5: Bidirectional Tree ---")
    root = NodeSolution("root")
    child_a = NodeSolution("A")
    child_b = NodeSolution("B")
    grandchild = NodeSolution("A1")

    root.add_child(child_a)
    root.add_child(child_b)
    child_a.add_child(grandchild)

    print(f"  root: {root}")
    print(f"  child_a: {child_a}")
    print(f"  grandchild: {grandchild}")
    print(f"  grandchild.parent.parent: {grandchild.parent.parent}")

    wr = weakref.ref(root)
    del root, child_a, child_b, grandchild
    gc.collect()
    print(f"  After del all: root alive? {wr() is not None}")

    print("\n" + "=" * 70)
    print("All exercises completed.")
    print("=" * 70)

    _verify()
    print("[OK] exercise_day_54.py verification passed")
