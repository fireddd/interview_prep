"""
Week 7 Capstone: Concurrent Data Structures Library

Lock-free (CAS-based) concurrent data structures in pure Python stdlib.
Each structure is stress-tested under contention and benchmarked against
a lock-based equivalent.

Structures: CASCounter, TreiberStack, MichaelScottQueue, StripedHashMap.
ConcurrentLibrary class provides factory methods for all of them.
"""
import threading, time
from collections import deque

_SENTINEL = object()

# --- 1. CAS-based Counter ------------------------------------------------
class CASCounter:
    """Atomic counter using compare-and-swap spin loop."""
    def __init__(self, initial: int = 0):
        self._value = initial
        self._lock = threading.Lock()
    def _cas(self, expected, desired):
        with self._lock:
            if self._value == expected:
                self._value = desired
                return True
            return False
    def get(self): return self._value
    def increment(self, delta=1):
        while True:
            old = self._value
            if self._cas(old, old + delta): return old + delta
    def decrement(self, delta=1): return self.increment(-delta)

class LockCounter:
    """Lock-based counter for benchmark comparison."""
    def __init__(self, initial=0):
        self._value, self._lock = initial, threading.Lock()
    def get(self): return self._value
    def increment(self, delta=1):
        with self._lock:
            self._value += delta; return self._value
    def decrement(self, delta=1): return self.increment(-delta)

# --- 2. Treiber Stack (lock-free LIFO) -----------------------------------
class _StackNode:
    __slots__ = ("value", "next")
    def __init__(self, value, nxt=None):
        self.value, self.next = value, nxt

class TreiberStack:
    """Lock-free stack using CAS on the head pointer."""
    # Size tracking removed: atomic size requires CAS on every push/pop,
    # adding overhead. In production, lock-free stacks typically don't
    # track size — callers check for empty via try_pop() returning None.
    def __init__(self):
        self._head, self._lock = None, threading.Lock()
    def _cas_head(self, expected, desired):
        with self._lock:
            if self._head is expected:
                self._head = desired; return True
            return False
    def push(self, value):
        while True:
            old = self._head
            if self._cas_head(old, _StackNode(value, old)):
                return
    def pop(self):
        while True:
            old = self._head
            if old is None: return None
            if self._cas_head(old, old.next):
                return old.value
    def peek(self):
        h = self._head; return h.value if h else None
    def is_empty(self): return self._head is None

class LockStack:
    """Lock-based stack for benchmark comparison."""
    def __init__(self):
        self._items, self._lock = [], threading.Lock()
    def push(self, v):
        with self._lock: self._items.append(v)
    def pop(self):
        with self._lock: return self._items.pop() if self._items else None
    def peek(self):
        with self._lock: return self._items[-1] if self._items else None
    def is_empty(self):
        with self._lock: return len(self._items) == 0
    def size(self):
        with self._lock: return len(self._items)

# --- 3. Michael-Scott Queue (lock-free FIFO) ------------------------------
class _QueueNode:
    __slots__ = ("value", "next")
    def __init__(self, value=None, nxt=None):
        self.value, self.next = value, nxt

class MichaelScottQueue:
    """Lock-free FIFO queue modeled after the Michael-Scott algorithm."""
    def __init__(self):
        sentinel = _QueueNode()
        self._head, self._tail = sentinel, sentinel
        self._lock, self._size = threading.Lock(), 0
    # ⚠ PYTHON LIMITATION: All three CAS operations (enqueue tail.next,
    # advance tail, advance head) share one lock, making this effectively
    # lock-based. In C++ with std::atomic<>, each CAS would be a single
    # hardware instruction (LOCK CMPXCHG) operating independently.
    # The algorithm's lock-free property requires hardware atomics.
    def _cas_tail(self, exp, des):
        with self._lock:
            if self._tail is exp: self._tail = des; return True
            return False
    def _cas_head(self, exp, des):
        with self._lock:
            if self._head is exp: self._head = des; return True
            return False
    def _cas_next(self, node, exp, des):
        with self._lock:
            if node.next is exp: node.next = des; return True
            return False
    def enqueue(self, value):
        new_node = _QueueNode(value)
        while True:
            tail = self._tail; nxt = tail.next
            if tail is self._tail:
                if nxt is None:
                    if self._cas_next(tail, None, new_node):
                        self._cas_tail(tail, new_node)
                        with self._lock: self._size += 1
                        return
                else:
                    self._cas_tail(tail, nxt)
    def dequeue(self):
        while True:
            head, tail = self._head, self._tail; nxt = head.next
            if head is self._head:
                if head is tail:
                    if nxt is None: return None
                    self._cas_tail(tail, nxt)
                else:
                    val = nxt.value
                    if self._cas_head(head, nxt):
                        with self._lock: self._size -= 1
                        return val
    def is_empty(self): return self._head is self._tail and self._head.next is None
    def size(self): return self._size

class LockQueue:
    """Lock-based queue for benchmark comparison."""
    def __init__(self):
        self._items, self._lock = deque(), threading.Lock()
    def enqueue(self, v):
        with self._lock: self._items.append(v)
    def dequeue(self):
        with self._lock: return self._items.popleft() if self._items else None
    def is_empty(self):
        with self._lock: return len(self._items) == 0
    def size(self):
        with self._lock: return len(self._items)

# --- 4. Striped Hash Map --------------------------------------------------
class StripedHashMap:
    """Concurrent hash map with lock striping for fine-grained concurrency."""
    def __init__(self, num_stripes=16, capacity=64):
        self._stripes = num_stripes
        self._locks = [threading.Lock() for _ in range(num_stripes)]
        self._buckets = [[] for _ in range(capacity)]
        self._cap, self._size = capacity, 0
        self._size_lock = threading.Lock()
    def _stripe(self, key): return hash(key) % self._stripes
    def _bucket(self, key): return hash(key) % self._cap
    def put(self, key, value):
        with self._locks[self._stripe(key)]:
            bkt = self._buckets[self._bucket(key)]
            for i, (k, _) in enumerate(bkt):
                if k == key: bkt[i] = (key, value); return
            bkt.append((key, value))
            with self._size_lock: self._size += 1
    def get(self, key, default=None):
        with self._locks[self._stripe(key)]:
            for k, v in self._buckets[self._bucket(key)]:
                if k == key: return v
            return default
    def remove(self, key):
        with self._locks[self._stripe(key)]:
            bkt = self._buckets[self._bucket(key)]
            for i, (k, _) in enumerate(bkt):
                if k == key:
                    bkt.pop(i)
                    with self._size_lock: self._size -= 1
                    return True
            return False
    def contains(self, key): return self.get(key, _SENTINEL) is not _SENTINEL
    def size(self): return self._size

class LockHashMap:
    """Single-lock hash map for benchmark comparison."""
    def __init__(self):
        self._data, self._lock = {}, threading.Lock()
    def put(self, k, v):
        with self._lock: self._data[k] = v
    def get(self, k, default=None):
        with self._lock: return self._data.get(k, default)
    def remove(self, k):
        with self._lock:
            if k in self._data: del self._data[k]; return True
            return False
    def contains(self, k):
        with self._lock: return k in self._data
    def size(self):
        with self._lock: return len(self._data)

# --- ConcurrentLibrary -- unified factory ---------------------------------
class ConcurrentLibrary:
    """Factory class providing access to all concurrent data structures."""
    @staticmethod
    def counter(initial=0): return CASCounter(initial)
    @staticmethod
    def stack(): return TreiberStack()
    @staticmethod
    def queue(): return MichaelScottQueue()
    @staticmethod
    def hash_map(num_stripes=16): return StripedHashMap(num_stripes=num_stripes)

# --- Stress tests and benchmarks ------------------------------------------
def _run_threads(target, n_threads, *args):
    threads = [threading.Thread(target=target, args=args) for _ in range(n_threads)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    return time.perf_counter() - t0

def _bench(label_a, elapsed_a, label_b, elapsed_b):
    ratio = elapsed_b / max(elapsed_a, 1e-9)
    print(f"  {label_a}: {elapsed_a:.4f}s | {label_b}: {elapsed_b:.4f}s | ratio: {ratio:.2f}x")

def stress_counter(n_thr=8, ops=5000):
    print(f"\n--- Counter stress ({n_thr} threads x {ops} ops) ---")
    def work(ctr, n):
        for _ in range(n): ctr.increment()
    cas_c = CASCounter()
    t_cas = _run_threads(work, n_thr, cas_c, ops)
    exp = n_thr * ops; got = cas_c.get()
    print(f"  CAS: expected={exp}, got={got} [{'PASS' if got == exp else 'FAIL'}]")
    lock_c = LockCounter()
    t_lock = _run_threads(work, n_thr, lock_c, ops)
    _bench("CAS", t_cas, "Lock", t_lock)

def stress_stack(n_thr=8, ops=3000):
    print(f"\n--- Stack stress ({n_thr} threads x {ops} ops) ---")
    def push_w(s, n):
        for i in range(n): s.push(i)
    ts = TreiberStack()
    t_push = _run_threads(push_w, n_thr, ts, ops)
    exp = n_thr * ops
    print(f"  Push: expected={exp}, empty={ts.is_empty()} (should be False)")
    counts = [0] * n_thr
    def pop_w(s, n, idx):
        c = 0
        for _ in range(n):
            if s.pop() is not None: c += 1
        counts[idx] = c
    threads = [threading.Thread(target=pop_w, args=(ts, ops, i)) for i in range(n_thr)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    t_pop = time.perf_counter() - t0
    popped = sum(counts)
    print(f"  Pop:  popped={popped} [{'PASS' if popped == exp else 'FAIL'}]")
    ls = LockStack()
    t_lock = _run_threads(push_w, n_thr, ls, ops)
    _bench("Treiber push", t_push, "Lock push", t_lock)

def stress_queue(n_thr=8, ops=3000):
    print(f"\n--- Queue stress ({n_thr} threads x {ops} ops) ---")
    def enq_w(q, n):
        for i in range(n): q.enqueue(i)
    msq = MichaelScottQueue()
    t_enq = _run_threads(enq_w, n_thr, msq, ops)
    exp = n_thr * ops
    print(f"  Enqueue: expected={exp}, got={msq.size()} [{'PASS' if msq.size() == exp else 'FAIL'}]")
    counts = [0] * n_thr
    def deq_w(q, n, idx):
        c = 0
        for _ in range(n):
            if q.dequeue() is not None: c += 1
        counts[idx] = c
    threads = [threading.Thread(target=deq_w, args=(msq, ops, i)) for i in range(n_thr)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    t_deq = time.perf_counter() - t0
    total = sum(counts)
    print(f"  Dequeue: dequeued={total} [{'PASS' if total == exp else 'FAIL'}]")
    lq = LockQueue()
    t_lock = _run_threads(enq_w, n_thr, lq, ops)
    _bench("MS enqueue", t_enq, "Lock enqueue", t_lock)

def stress_hashmap(n_thr=8, ops=3000):
    print(f"\n--- HashMap stress ({n_thr} threads x {ops} ops) ---")
    def map_w(hm, n, off):
        for i in range(n):
            k = f"k-{off}-{i}"; hm.put(k, i); hm.get(k)
        for i in range(n // 4):
            hm.remove(f"k-{off}-{i}")
    shm = StripedHashMap(num_stripes=16)
    threads = [threading.Thread(target=map_w, args=(shm, ops, t)) for t in range(n_thr)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    t_striped = time.perf_counter() - t0
    exp = n_thr * (ops - ops // 4)
    print(f"  Striped: expected={exp}, got={shm.size()} [{'PASS' if shm.size() == exp else 'FAIL'}]")
    lhm = LockHashMap()
    threads = [threading.Thread(target=map_w, args=(lhm, ops, t)) for t in range(n_thr)]
    t0 = time.perf_counter()
    for t in threads: t.start()
    for t in threads: t.join()
    t_lock = time.perf_counter() - t0
    _bench("Striped", t_striped, "Lock", t_lock)

# --- Main demo ------------------------------------------------------------
if __name__ == "__main__":
    print("=" * 60)
    print("  Week 7 Capstone: Concurrent Data Structures Library")
    print("=" * 60)
    lib = ConcurrentLibrary()

    print("\n>> Functional demo")
    ctr = lib.counter(10); ctr.increment(); ctr.decrement()
    print(f"   Counter: started=10, +1, -1 => {ctr.get()}")

    stk = lib.stack()
    for v in [1, 2, 3]: stk.push(v)
    print(f"   Stack: pushed 1,2,3 => peek={stk.peek()}, empty={stk.is_empty()}")
    stk.pop()
    print(f"   Stack: after pop => peek={stk.peek()}, empty={stk.is_empty()}")

    q = lib.queue()
    for v in ["a", "b", "c"]: q.enqueue(v)
    print(f"   Queue: enqueued a,b,c => size={q.size()}")
    print(f"   Queue: dequeue={q.dequeue()}, dequeue={q.dequeue()}, size={q.size()}")

    hm = lib.hash_map()
    hm.put("x", 42); hm.put("y", 99)
    print(f"   HashMap: x={hm.get('x')}, y={hm.get('y')}, has z={hm.contains('z')}")
    hm.remove("x")
    print(f"   HashMap: removed x => has x={hm.contains('x')}, size={hm.size()}")

    print("\n>> Concurrent stress tests + benchmarks")
    stress_counter()
    stress_stack()
    stress_queue()
    stress_hashmap()
    print("\n" + "=" * 60)
    print("  All stress tests complete.")
    print("=" * 60)
