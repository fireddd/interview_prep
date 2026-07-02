"""
Exercise -- Day 6: RLock and Lock Granularity
===============================================

QUIZ (5 MCQs)

Q1: A thread calls acquire() twice on a Lock it already holds. What happens?
    A) Ignored  B) Released and re-acquired  C) Deadlocks  D) RuntimeError
Q2: How does RLock differ from Lock?
    A) Faster   B) Same thread can acquire repeatedly (paired with release)
    C) Multiple threads hold it  D) Auto-releases on thread exit
Q3: One lock protects a 1000-key dict; most ops touch one key. Main drawback?
    A) Deadlocks  B) Memory waste  C) Serializes unrelated ops  D) Readability
Q4: Lock held during 500ms of pure math THEN a shared-counter update. Fix?
    A) Use RLock  B) Lock only the counter update  C) Daemon thread  D) Two locks
Q5: Public method locks, then calls helper that also locks the same Lock. Fix?
    A) Remove helper lock  B) Use RLock  C) A or B depending on context  D) Timeout

ANSWERS: Q1=C  Q2=B  Q3=C  Q4=B  Q5=C
"""

import threading
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Easy    Time limit: 10 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


NUM_BUCKETS = 8


# ============================================================================
# EXERCISE 1 -- RLock in a Recursive Function
# ============================================================================
# add_recursive(n): acquire RLock, add n to total, recurse with n-1, release.
# A plain Lock would deadlock on the recursive call; RLock does not.

class SharedAccumulator:
    def __init__(self):
        self.total = 0
        self.lock = None  # TODO: threading.RLock()

    def add_recursive(self, n):
        # TODO: acquire lock, if n>0 add n and recurse, release
        pass

    def get_total(self):
        return self.total


def exercise_1_rlock_recursive():
    acc = SharedAccumulator()
    values = [10, 20, 15]
    threads = [threading.Thread(target=acc.add_recursive, args=(v,)) for v in values]
    for t in threads: t.start()
    for t in threads: t.join()
    expected = sum(v * (v + 1) // 2 for v in values)
    actual = acc.get_total()
    print(f"  Ex1 -- expected {expected}, got {actual}  "
          f"{'PASS' if actual == expected else 'FAIL'}")


# ============================================================================
# EXERCISE 2 -- Lock vs RLock: Demonstrating the Deadlock
# ============================================================================
# Both classes: increment() locks then calls _do_increment() which also locks.
# LockedCounter (Lock) deadlocks.  RLockedCounter (RLock) works.

class LockedCounter:
    def __init__(self):
        self.value = 0
        self.lock = None  # TODO: threading.Lock()

    def _do_increment(self):
        pass  # TODO: acquire, self.value += 1, release

    def increment(self):
        pass  # TODO: acquire, call _do_increment(), release


class RLockedCounter:
    def __init__(self):
        self.value = 0
        self.lock = None  # TODO: threading.RLock()

    def _do_increment(self):
        pass  # TODO: acquire, self.value += 1, release

    def increment(self):
        pass  # TODO: acquire, call _do_increment(), release


def exercise_2_lock_vs_rlock():
    # Prove Lock deadlocks on reentrant acquire (with timeout)
    lc = LockedCounter()
    lc.lock = threading.Lock()
    deadlocked = [False]

    def try_reentrant():
        lc.lock.acquire()
        if not lc.lock.acquire(timeout=0.3):
            deadlocked[0] = True
        else:
            lc.lock.release()
        lc.lock.release()

    t = threading.Thread(target=try_reentrant)
    t.start(); t.join()
    print(f"  Ex2 -- Lock reentrant deadlocked: {deadlocked[0]}")

    # RLock works fine
    rc = RLockedCounter()
    for _ in range(100):
        rc.increment()
    print(f"  Ex2 -- RLock counter={rc.value}  "
          f"{'PASS' if rc.value == 100 else 'FAIL'}")


# ============================================================================
# EXERCISE 3 -- Coarse-Grained to Fine-Grained Locking
# ============================================================================
# CoarseGrainedTable: one lock for everything (reference).
# FineGrainedTable: one lock PER BUCKET -- fill in put/get/size.

class CoarseGrainedTable:
    def __init__(self):
        self.lock = threading.Lock()
        self.buckets = {i: [] for i in range(NUM_BUCKETS)}

    def _bid(self, key): return hash(key) % NUM_BUCKETS

    def put(self, key, value):
        with self.lock: self.buckets[self._bid(key)].append((key, value))

    def get(self, key):
        with self.lock: return [v for k, v in self.buckets[self._bid(key)] if k == key]

    def size(self):
        with self.lock: return sum(len(b) for b in self.buckets.values())


class FineGrainedTable:
    def __init__(self):
        self.buckets = {i: [] for i in range(NUM_BUCKETS)}
        self.locks = None  # TODO: {i: threading.Lock() for i in range(NUM_BUCKETS)}

    def _bid(self, key): return hash(key) % NUM_BUCKETS

    def put(self, key, value):
        pass  # TODO: lock only the target bucket

    def get(self, key):
        pass  # TODO: lock only the target bucket

    def size(self):
        pass  # TODO: acquire ALL bucket locks for a consistent snapshot


def exercise_3_coarse_to_fine():
    def fill(table, start, count):
        for i in range(start, start + count):
            table.put(f"k{i}", i)

    for label, tbl in [("Coarse", CoarseGrainedTable()), ("Fine", FineGrainedTable())]:
        ts = [threading.Thread(target=fill, args=(tbl, s, 100)) for s in range(0, 400, 100)]
        for t in ts: t.start()
        for t in ts: t.join()
        n = tbl.size()
        print(f"  Ex3 -- {label:6s} size={n}  {'PASS' if n == 400 else 'FAIL'}")


# ============================================================================
# EXERCISE 4 -- Minimize the Critical Section
# ============================================================================
# BadCriticalSection holds the lock during expensive_compute (no shared state).
# Fix GoodCriticalSection: compute OUTSIDE the lock, append INSIDE.

def expensive_compute(x):
    time.sleep(0.05)
    return x * x


class BadCriticalSection:
    def __init__(self):
        self.lock = threading.Lock()
        self.results = []

    def process(self, value):
        with self.lock:
            result = expensive_compute(value)  # no shared state!
            self.results.append(result)


class GoodCriticalSection:
    def __init__(self):
        self.lock = threading.Lock()
        self.results = []

    def process(self, value):
        pass  # TODO: compute outside lock, append inside lock


def exercise_4_minimize_critical_section():
    for label, obj in [("Bad ", BadCriticalSection()), ("Good", GoodCriticalSection())]:
        t0 = time.time()
        ts = [threading.Thread(target=obj.process, args=(i,)) for i in range(8)]
        for t in ts: t.start()
        for t in ts: t.join()
        elapsed = time.time() - t0
        ok = sorted(obj.results) == sorted(i * i for i in range(8))
        print(f"  Ex4 -- {label}: {elapsed:.3f}s  correct={ok}  {'PASS' if ok else 'FAIL'}")


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

class _SolAccumulator:
    def __init__(self):
        self.total = 0
        self.lock = threading.RLock()

    def add_recursive(self, n):
        with self.lock:
            if n > 0:
                self.total += n
                self.add_recursive(n - 1)

    def get_total(self):
        with self.lock:
            return self.total


class _SolRLockedCounter:
    def __init__(self):
        self.value = 0
        self.lock = threading.RLock()

    def _do_increment(self):
        with self.lock:
            self.value += 1

    def increment(self):
        with self.lock:
            self._do_increment()


class _SolFineTable:
    def __init__(self):
        self.buckets = {i: [] for i in range(NUM_BUCKETS)}
        self.locks = {i: threading.Lock() for i in range(NUM_BUCKETS)}

    def _bid(self, key): return hash(key) % NUM_BUCKETS

    def put(self, key, value):
        bid = self._bid(key)
        with self.locks[bid]:
            self.buckets[bid].append((key, value))

    def get(self, key):
        bid = self._bid(key)
        with self.locks[bid]:
            return [v for k, v in self.buckets[bid] if k == key]

    def size(self):
        for i in range(NUM_BUCKETS): self.locks[i].acquire()
        try:
            return sum(len(b) for b in self.buckets.values())
        finally:
            for i in range(NUM_BUCKETS): self.locks[i].release()


class _SolGoodCritical:
    def __init__(self):
        self.lock = threading.Lock()
        self.results = []

    def process(self, value):
        result = expensive_compute(value)
        with self.lock:
            self.results.append(result)


# ============================================================================

if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 4: RLOCK AND LOCK GRANULARITY")
    print("=" * 60)
    print("\n  Running SOLUTION classes...\n")

    # Ex1
    acc = _SolAccumulator()
    vals = [10, 20, 15]
    ts = [threading.Thread(target=acc.add_recursive, args=(v,)) for v in vals]
    for t in ts: t.start()
    for t in ts: t.join()
    exp = sum(v * (v + 1) // 2 for v in vals)
    print(f"  Ex1 -- expected {exp}, got {acc.get_total()}  "
          f"{'PASS' if acc.get_total() == exp else 'FAIL'}")

    # Ex2
    rc = _SolRLockedCounter()
    for _ in range(100): rc.increment()
    print(f"  Ex2 -- RLock counter={rc.value}  "
          f"{'PASS' if rc.value == 100 else 'FAIL'}")

    # Ex3
    ft = _SolFineTable()
    ts = [threading.Thread(target=lambda s=s: [ft.put(f"k{i}", i)
          for i in range(s, s + 100)]) for s in range(0, 400, 100)]
    for t in ts: t.start()
    for t in ts: t.join()
    print(f"  Ex3 -- Fine   size={ft.size()}  "
          f"{'PASS' if ft.size() == 400 else 'FAIL'}")

    # Ex4
    good = _SolGoodCritical()
    t0 = time.time()
    ts = [threading.Thread(target=good.process, args=(i,)) for i in range(8)]
    for t in ts: t.start()
    for t in ts: t.join()
    elapsed = time.time() - t0
    ok = sorted(good.results) == sorted(i * i for i in range(8))
    print(f"  Ex4 -- Good: {elapsed:.3f}s  correct={ok}  {'PASS' if ok else 'FAIL'}")

    print("\n" + "=" * 60)
    print("  ALL EXERCISES COMPLETE")
    print("=" * 60 + "\n")
