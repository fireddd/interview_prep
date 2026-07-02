"""
Exercise -- Day 62: Atomic Patterns
=====================================

Three patterns central to concurrent programming:

1. ATOMIC vs NON-ATOMIC -- `counter += 1` is NOT atomic (LOAD / ADD /
   STORE can interleave).  list.append IS atomic under the GIL.

2. SimpleQueue BENCH -- queue.SimpleQueue uses a lock-free C layer and
   beats queue.Queue in raw throughput for simple FIFO workloads.

3. COW CONFIG -- Readers grab a dict reference (no lock).  Writers
   build a *new* dict and swap the reference atomically under the GIL.

QUIZ SECTION
------------
Q1: Which operation is effectively atomic under CPython's GIL?
    A) x = x + 1       B) my_list.append(42)
    C) d[k] = d.get(k, 0) + 1   D) counter += 1

Q2: Why does `counter += 1` lose updates without a lock?
    A) Python raises RuntimeError on concurrent int access
    B) The GIL can release between LOAD, ADD, and STORE bytecodes
    C) Integers are immutable so += always silently fails
    D) += is defined as non-thread-safe by the language spec

Q3: What advantage does SimpleQueue have over Queue?
    A) It supports priority ordering
    B) It has a built-in maxsize for back-pressure
    C) Simpler locking (lock-free C impl) makes put/get faster
    D) It automatically batches items for throughput

Q4: How does a COW writer publish new configuration?
    A) Acquires a read lock, mutates in place, releases the lock
    B) Builds a new dict then atomically replaces the shared reference
    C) Sends the new config to each reader via a queue
    D) Sets a dirty flag; readers merge on next read

Q5: Why do COW readers not need a lock?
    A) Python dicts are thread-safe for all mutations
    B) Reference assignment is GIL-atomic and the dict is never mutated
    C) Readers use thread-local storage with automatic sync
    D) The OS provides memory-mapped file locking for dicts

QUIZ ANSWERS
------------
Q1: B -- list.append is one bytecode call; the others are multi-step.
Q2: B -- LOAD_GLOBAL / BINARY_ADD / STORE_GLOBAL can interleave.
Q3: C -- No task_done/join overhead; C-level lock-free path.
Q4: B -- New dict + single reference swap = consistent snapshot.
Q5: B -- Atomic ref swap + immutable-after-publish = no lock needed.
"""

import threading, time, random
from queue import Queue, SimpleQueue

# ---------------------------------------------------------------------------

# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Hard    Time limit: 30 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────

# EXERCISE 1 -- Atomic vs Non-Atomic Counter
# ---------------------------------------------------------------------------
# Requirements:
# - UnsafeCounter: self.value += 1 with no lock.
# - SafeCounter:   self.value += 1 guarded by a Lock.
# - Race `num_threads` threads, each doing `increments_per` increments.
# - Return (unsafe_value, safe_value, expected_value).

def exercise_1_atomic_vs_nonatomic(num_threads=10, increments_per=50_000):
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 2 -- SimpleQueue vs Queue Benchmark
# ---------------------------------------------------------------------------
# Requirements:
# - For each queue type, run `num_producers` and `num_consumers` threads.
# - Producers put `items_per_producer` ints; consumers get until None.
# - After producers finish, enqueue one None per consumer.
# - Time each run; return {"SimpleQueue": t1, "Queue": t2}.

def exercise_2_simplequeue_bench(num_producers=4, num_consumers=4,
                                 items_per_producer=100_000):
    pass  # TODO

# ---------------------------------------------------------------------------
# EXERCISE 3 -- Copy-on-Write Configuration
# ---------------------------------------------------------------------------
# Requirements:
# - COWConfig class: read() returns self._config (no lock); update(k,v)
#   copies dict, sets k=v, swaps ref; version() returns counter (locked).
# - Readers loop calling read() until a stop event, counting reads and
#   checking snapshot consistency (_ver field is always an int).
# - Writers each do `writes_per` updates.
# - Return (total_reads, total_writes, final_version).

def exercise_3_cow_config(num_readers=6, num_writers=2, writes_per=5_000):
    pass  # TODO

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class UnsafeCounter:
    def __init__(self):
        self.value = 0
    def increment(self):
        self.value += 1

class SafeCounter:
    def __init__(self):
        self.value = 0
        self._lock = threading.Lock()
    def increment(self):
        with self._lock:
            self.value += 1

class COWConfig:
    def __init__(self, initial: dict):
        self._config = dict(initial)
        self._version = 0
        self._write_lock = threading.Lock()
    def read(self) -> dict:
        return self._config
    def update(self, key, value):
        with self._write_lock:
            new = dict(self._config)
            self._version += 1
            new[key] = value
            new["_ver"] = self._version
            self._config = new
    def version(self) -> int:
        with self._write_lock:
            return self._version

def solution_1():
    """Atomic vs non-atomic counter race."""
    N, INC = 10, 50_000
    expected = N * INC

    unsafe = UnsafeCounter()
    def unsafe_work():
        for _ in range(INC):
            unsafe.increment()
    ts = [threading.Thread(target=unsafe_work) for _ in range(N)]
    for t in ts: t.start()
    for t in ts: t.join()

    safe = SafeCounter()
    def safe_work():
        for _ in range(INC):
            safe.increment()
    ts = [threading.Thread(target=safe_work) for _ in range(N)]
    for t in ts: t.start()
    for t in ts: t.join()

    print("=== Solution 1: Atomic vs Non-Atomic Counter ===")
    print(f"  Expected : {expected}")
    print(f"  Unsafe   : {unsafe.value}  (lost {expected - unsafe.value})")
    print(f"  Safe     : {safe.value}")
    assert safe.value == expected
    print(f"  Check    : PASSED\n")
    return unsafe.value, safe.value, expected

def solution_2():
    """Benchmark SimpleQueue vs Queue."""
    NP, NC, IPP = 4, 4, 100_000
    results = {}
    for label, QCls in [("SimpleQueue", SimpleQueue), ("Queue", Queue)]:
        q = QCls()
        consumed = [0] * NC
        def producer():
            for i in range(IPP):
                q.put(i)
        def consumer(idx):
            c = 0
            while True:
                if q.get() is None:
                    break
                c += 1
            consumed[idx] = c
        ps = [threading.Thread(target=producer) for _ in range(NP)]
        cs = [threading.Thread(target=consumer, args=(i,)) for i in range(NC)]
        t0 = time.perf_counter()
        for t in cs: t.start()
        for t in ps: t.start()
        for t in ps: t.join()
        for _ in range(NC):
            q.put(None)
        for t in cs: t.join()
        elapsed = time.perf_counter() - t0
        assert sum(consumed) == NP * IPP
        results[label] = elapsed

    print("=== Solution 2: SimpleQueue vs Queue Benchmark ===")
    print(f"  Producers x items : {NP} x {IPP}")
    print(f"  SimpleQueue       : {results['SimpleQueue']:.4f}s")
    print(f"  Queue             : {results['Queue']:.4f}s")
    r = results["Queue"] / max(results["SimpleQueue"], 1e-9)
    print(f"  Speedup (Q/SQ)    : {r:.2f}x\n")
    return results

def solution_3():
    """COW config with concurrent readers and writers."""
    NR, NW, WPW = 6, 2, 5_000
    cfg = COWConfig({"app": "demo", "_ver": 0})
    stop = threading.Event()
    read_counts = [0] * NR
    ok = [True] * NR

    def reader(idx):
        c = 0
        while not stop.is_set():
            snap = cfg.read()
            if not isinstance(snap.get("_ver", 0), int):
                ok[idx] = False
            c += 1
        read_counts[idx] = c

    def writer():
        for _ in range(WPW):
            cfg.update("ts", time.monotonic())

    rs = [threading.Thread(target=reader, args=(i,)) for i in range(NR)]
    ws = [threading.Thread(target=writer) for _ in range(NW)]
    for t in rs: t.start()
    for t in ws: t.start()
    for t in ws: t.join()
    stop.set()
    for t in rs: t.join()

    total_reads = sum(read_counts)
    total_writes = NW * WPW
    fv = cfg.version()
    print("=== Solution 3: Copy-on-Write Config ===")
    print(f"  Total reads   : {total_reads}")
    print(f"  Total writes  : {total_writes}")
    print(f"  Final version : {fv}")
    assert all(ok), "Inconsistent snapshot detected!"
    assert fv == total_writes
    print(f"  Checks        : PASSED\n")
    return total_reads, total_writes, fv

# ===================================================================
if __name__ == "__main__":
    print("Day 44 -- Atomic Patterns\n")
    t0 = time.perf_counter()
    solution_1()
    solution_2()
    solution_3()
    print(f"All solutions completed in {time.perf_counter() - t0:.3f}s")
