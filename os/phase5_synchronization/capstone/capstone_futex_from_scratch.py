#!/usr/bin/env python3
"""
Capstone: Userspace Synchronization Primitives from Scratch
===========================================================

Builds sync primitives from the ground up: spinlock, futex-based mutex,
condition variable, and benchmarks measuring latency distributions.

WHY FUTEXES EXIST: Before futexes, every lock/unlock required a syscall even
when uncontended. Futexes split the path: uncontended = userspace CAS (~5-25ns),
contended = kernel sleep via futex(FUTEX_WAIT). The kernel only gets involved
when a thread actually needs to sleep.

THREE-STATE MUTEX (Drepper's "Futexes Are Tricky"):
  0 = UNLOCKED           -- CAS(0->1) to acquire
  1 = LOCKED_NO_WAITERS  -- CAS(1->0) to release, skip wake syscall
  2 = LOCKED_WITH_WAITERS -- release sets 0 + FUTEX_WAKE(1)
State 2 tells the unlocker "someone is sleeping, you must call wake."
State 1 says "skip the wake syscall." This eliminates unnecessary wakes.

HFT RELEVANCE: Well-designed trading systems partition data so threads rarely
collide. The uncontended fast path dominates, making futex overhead near-zero.
Contention on a hot-path mutex signals a design bug -- real firms use per-core
queues and lock-free structures. HFT cares about p99/p999 latency, not mean.

Platform: Linux uses real futex syscall via ctypes. macOS falls back to
threading.Condition preserving the same three-state semantics.
"""

import ctypes, ctypes.util, platform, statistics, sys, threading, time
from typing import List, Optional

IS_LINUX = platform.system() == "Linux"
UNLOCKED, LOCKED_NO_WAITERS, LOCKED_WITH_WAITERS = 0, 1, 2

# ===================================================================
# Section 1: Atomic Operations via ctypes
# ===================================================================

class AtomicInt:
    """Integer in ctypes.c_int for stable address (futex) and simulated CAS."""
    def __init__(self, value: int = 0):
        self._val = ctypes.c_int(value)
        self._lk = threading.Lock()

    @property
    def address(self) -> int:
        return ctypes.addressof(self._val)

    def load(self) -> int:
        return self._val.value

    def store(self, v: int) -> None:
        self._val.value = v

    def cas(self, expected: int, desired: int) -> bool:
        with self._lk:
            if self._val.value == expected:
                self._val.value = desired
                return True
            return False

    def exchange(self, new: int) -> int:
        with self._lk:
            old = self._val.value
            self._val.value = new
            return old

# ===================================================================
# Section 2: Futex Helpers (Linux) / no-ops on macOS
# ===================================================================

if IS_LINUX:
    _libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    SYS_FUTEX, FUTEX_WAIT_PRIV, FUTEX_WAKE_PRIV = 202, 128, 129

    def _futex_wait(addr: int, expected: int) -> int:
        return _libc.syscall(ctypes.c_long(SYS_FUTEX), ctypes.c_void_p(addr),
                             ctypes.c_int(FUTEX_WAIT_PRIV),
                             ctypes.c_int(expected), ctypes.c_void_p(0))

    def _futex_wake(addr: int, count: int = 1) -> int:
        return _libc.syscall(ctypes.c_long(SYS_FUTEX), ctypes.c_void_p(addr),
                             ctypes.c_int(FUTEX_WAKE_PRIV), ctypes.c_int(count))

# ===================================================================
# Section 3: Spinlock with Exponential Backoff
# ===================================================================

class Spinlock:
    """TAS spinlock with exponential backoff. Best for ultra-short critical sections."""
    def __init__(self, backoff_min: float = 1e-7, backoff_max: float = 1e-4):
        self._state = AtomicInt(UNLOCKED)
        self._bmin, self._bmax = backoff_min, backoff_max

    def acquire(self) -> None:
        delay = self._bmin
        while not self._state.cas(UNLOCKED, LOCKED_NO_WAITERS):
            time.sleep(delay)
            delay = min(delay * 2, self._bmax)

    def release(self) -> None:
        self._state.store(UNLOCKED)

    def __enter__(self):
        self.acquire(); return self

    def __exit__(self, *a):
        self.release()

# ===================================================================
# Section 4: Futex-Based Mutex (Three-State Design)
# ===================================================================

class FutexMutex:
    """Three-state mutex: futex on Linux, Condition fallback on macOS."""
    def __init__(self):
        self._state = AtomicInt(UNLOCKED)
        if not IS_LINUX:
            self._cond = threading.Condition(threading.Lock())

    def acquire(self) -> None:
        # Fast path: uncontended CAS(0 -> 1)
        if self._state.cas(UNLOCKED, LOCKED_NO_WAITERS):
            return
        # Slow path: mark waiters and sleep
        c = self._state.load()
        if c != UNLOCKED and c != LOCKED_WITH_WAITERS:
            c = self._state.exchange(LOCKED_WITH_WAITERS)
        while c != UNLOCKED:
            self._wait(LOCKED_WITH_WAITERS)
            c = self._state.exchange(LOCKED_WITH_WAITERS)

    def release(self) -> None:
        # Fast unlock: CAS(1 -> 0) -- no waiters, skip wake
        if self._state.cas(LOCKED_NO_WAITERS, UNLOCKED):
            return
        # Waiters exist: store 0 + wake one
        self._state.store(UNLOCKED)
        self._wake(1)

    def _wait(self, expected: int) -> None:
        if IS_LINUX:
            _futex_wait(self._state.address, expected)
        else:
            with self._cond:
                if self._state.load() == expected:
                    self._cond.wait(timeout=0.01)

    def _wake(self, count: int) -> None:
        if IS_LINUX:
            _futex_wake(self._state.address, count)
        else:
            with self._cond:
                self._cond.notify(count)

    def __enter__(self):
        self.acquire(); return self

    def __exit__(self, *a):
        self.release()

# ===================================================================
# Section 5: Condition Variable (built on FutexMutex)
# ===================================================================

class ConditionVariable:
    """Condition variable on top of FutexMutex. wait/notify/notify_all."""
    def __init__(self, mutex: FutexMutex):
        self._mutex = mutex
        self._waiters = AtomicInt(0)
        self._seq = AtomicInt(0)  # sequence counter prevents lost wakes
        if not IS_LINUX:
            self._cond = threading.Condition(threading.Lock())

    def wait(self) -> None:
        """Release mutex, sleep until notified, re-acquire mutex."""
        seq = self._seq.load()
        self._atomic_add(self._waiters, 1)
        self._mutex.release()
        # Sleep until sequence counter changes
        if IS_LINUX:
            _futex_wait(self._seq.address, seq)
        else:
            with self._cond:
                if self._seq.load() == seq:
                    self._cond.wait(timeout=0.05)
        self._atomic_add(self._waiters, -1)
        self._mutex.acquire()

    def notify(self) -> None:
        self._bump_seq()
        if self._waiters.load() > 0:
            self._signal(1)

    def notify_all(self) -> None:
        self._bump_seq()
        n = self._waiters.load()
        if n > 0:
            self._signal(n)

    def _bump_seq(self) -> None:
        while True:
            old = self._seq.load()
            if self._seq.cas(old, old + 1):
                return

    def _signal(self, count: int) -> None:
        if IS_LINUX:
            _futex_wake(self._seq.address, count)
        else:
            with self._cond:
                self._cond.notify(count)

    @staticmethod
    def _atomic_add(atom: AtomicInt, delta: int) -> None:
        while True:
            old = atom.load()
            if atom.cas(old, old + delta):
                return

# ===================================================================
# Section 6: Benchmark Suite
# ===================================================================

def _pct(data: List[float], p: float) -> float:
    s = sorted(data)
    return s[min(int(len(s) * p / 100), len(s) - 1)]

def _stats(name: str, ns: List[float]) -> None:
    print(f"  {name}: n={len(ns)}  min={min(ns):.0f}  mean={statistics.mean(ns):.0f}"
          f"  p50={_pct(ns,50):.0f}  p99={_pct(ns,99):.0f}  max={max(ns):.0f} ns")

def bench_uncontended(lock, iters: int = 50_000) -> List[float]:
    """Fast path: single-thread lock/unlock latency."""
    lats = []
    for _ in range(iters):
        t0 = time.perf_counter_ns()
        lock.acquire(); lock.release()
        lats.append(time.perf_counter_ns() - t0)
    return lats

def bench_contended(factory, threads: int, ops: int = 5_000) -> List[float]:
    """Slow path: multi-thread contention latency."""
    lock = factory()
    all_lats = [[] for _ in range(threads)]
    barrier = threading.Barrier(threads)
    def worker(tid):
        barrier.wait()
        for _ in range(ops):
            t0 = time.perf_counter_ns()
            lock.acquire(); lock.release()
            all_lats[tid].append(time.perf_counter_ns() - t0)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(threads)]
    for t in ts: t.start()
    for t in ts: t.join()
    return [x for sub in all_lats for x in sub]

def bench_condvar(n_prod: int = 2, n_items: int = 2000) -> float:
    """Producer-consumer throughput via ConditionVariable."""
    mx = FutexMutex(); cv = ConditionVariable(mx)
    q: List[int] = []; done = [False]; consumed = [0]
    per = n_items // n_prod
    def producer(pid):
        for i in range(per):
            mx.acquire(); q.append(i); cv.notify(); mx.release()
    def consumer():
        while True:
            mx.acquire()
            while not q and not done[0]: cv.wait()
            if not q and done[0]: mx.release(); return
            q.pop(0); consumed[0] += 1; mx.release()
    t0 = time.perf_counter()
    ct = threading.Thread(target=consumer); ct.start()
    ps = [threading.Thread(target=producer, args=(i,)) for i in range(n_prod)]
    for p in ps: p.start()
    for p in ps: p.join()
    mx.acquire(); done[0] = True; cv.notify_all(); mx.release()
    ct.join()
    return time.perf_counter() - t0

def run_benchmarks() -> None:
    hdr = f"Benchmark | {platform.system()} {platform.machine()} | " \
          f"{'futex' if IS_LINUX else 'Condition fallback'}"
    print(f"\n{'='*65}\n  {hdr}\n{'='*65}")

    print("\n[1] Uncontended (fast path)")
    _stats("Spinlock ", bench_uncontended(Spinlock()))
    _stats("FutexMutex", bench_uncontended(FutexMutex()))

    print("\n[2] Contended (slow path)")
    for n in [2, 4, 8]:
        _stats(f"Spinlock  {n}T", bench_contended(Spinlock, n))
        _stats(f"FutexMutex {n}T", bench_contended(FutexMutex, n))

    print("\n[3] CondVar producer-consumer")
    for np in [1, 2, 4]:
        t = bench_condvar(np, 2000)
        items = (2000 // np) * np
        print(f"  {np} prod, {items} items: {t*1000:.1f} ms ({items/t:.0f} ops/s)")
    print(f"\n{'='*65}")

# ===================================================================
# Section 7: Correctness Smoke Tests
# ===================================================================

def smoke_test_mutex() -> None:
    mx, ctr, N, OPS = FutexMutex(), [0], 8, 5000
    def w():
        for _ in range(OPS): mx.acquire(); ctr[0] += 1; mx.release()
    ts = [threading.Thread(target=w) for _ in range(N)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert ctr[0] == N * OPS, f"Mutex broken: {ctr[0]} != {N*OPS}"
    print(f"[PASS] Mutex: {ctr[0]} == {N*OPS}")

def smoke_test_spinlock() -> None:
    lk, ctr, N, OPS = Spinlock(), [0], 4, 5000
    def w():
        for _ in range(OPS):
            with lk: ctr[0] += 1
    ts = [threading.Thread(target=w) for _ in range(N)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert ctr[0] == N * OPS, f"Spinlock broken: {ctr[0]} != {N*OPS}"
    print(f"[PASS] Spinlock: {ctr[0]} == {N*OPS}")

def smoke_test_condvar() -> None:
    mx = FutexMutex(); cv = ConditionVariable(mx)
    q: List[int] = []; results: List[int] = []; done = [False]
    def producer():
        for i in range(100):
            mx.acquire(); q.append(i); cv.notify(); mx.release()
        mx.acquire(); done[0] = True; cv.notify_all(); mx.release()
    def consumer():
        while True:
            mx.acquire()
            while not q and not done[0]: cv.wait()
            if not q and done[0]: mx.release(); return
            results.append(q.pop(0)); mx.release()
    c = threading.Thread(target=consumer); c.start()
    p = threading.Thread(target=producer); p.start()
    p.join(); c.join()
    assert results == list(range(100)), f"CondVar lost items: {len(results)}"
    print(f"[PASS] CondVar: 100 items consumed in order")

if __name__ == "__main__":
    print("Running correctness tests...\n")
    smoke_test_spinlock()
    smoke_test_mutex()
    smoke_test_condvar()
    print("\nAll tests passed.")
    run_benchmarks()
