#!/usr/bin/env python3
"""
Capstone: Async I/O Engine with Ring Buffer
============================================

Implements a simplified io_uring-style asynchronous I/O engine in pure Python.

HOW io_uring WORKS: Two ring buffers shared between user and kernel space --
a Submission Queue (SQ) where the app posts I/O requests, and a Completion
Queue (CQ) where the kernel posts results. One io_uring_enter() syscall can
submit a batch of requests AND reap completions simultaneously.

WHY THIS MATTERS FOR HFT:
  - Synchronous read()/write() blocks the calling thread. A market data handler
    doing sync disk I/O stalls the hot path, adding microseconds of jitter.
  - io_uring decouples I/O from the critical path: queue a write to the SQ,
    continue processing the next market update, harvest completions later.
  - Batching: one syscall submits N requests. Audit logging, position snapshots,
    and replay writes go from O(N) syscalls to O(1).
  - SQPOLL mode: kernel spins a thread to drain the SQ -- zero syscalls on the
    hot path.

THIS IMPLEMENTATION: fixed-size ring buffer (power-of-2, head/tail masking),
worker threads as the "kernel side", a CQ with completion callbacks, and
benchmarks comparing batched async vs synchronous I/O.
"""

import os, statistics, tempfile, threading, time
from typing import Any, Callable, Dict, List, Optional, Tuple

# ===================================================================
# Section 1: I/O Request and Completion Structures
# ===================================================================

class IORequest:
    """SQE (submission queue entry), analogous to io_uring_sqe.
    user_data is echoed back in the CQE so the app can match completions."""
    __slots__ = ("op", "fd", "data", "offset", "length", "user_data", "callback")
    OP_WRITE, OP_READ, OP_FSYNC = 0, 1, 2

    def __init__(self, op: int, fd: int, data: bytes, offset: int,
                 length: int, user_data: int = 0,
                 callback: Optional[Callable] = None):
        self.op, self.fd, self.data = op, fd, data
        self.offset, self.length = offset, length
        self.user_data, self.callback = user_data, callback


class IOCompletion:
    """CQE (completion queue entry). result = bytes transferred or -errno."""
    __slots__ = ("user_data", "result", "latency_ns", "callback")

    def __init__(self, user_data: int, result: int, latency_ns: int,
                 callback: Optional[Callable] = None):
        self.user_data, self.result = user_data, result
        self.latency_ns, self.callback = latency_ns, callback

# ===================================================================
# Section 2: Ring Buffer (Power-of-2 Masking)
# ===================================================================

class RingBuffer:
    """Fixed-size ring buffer using head/tail indices with bitmask.

    Real io_uring uses memory-mapped pages; size is always a power of 2 so
    (index & mask) gives the slot without modulo. We use threading.Condition
    for correctness -- real implementations use acquire/release atomics.
    """
    def __init__(self, capacity: int = 256):
        if capacity & (capacity - 1) != 0:
            raise ValueError("Capacity must be a power of 2")
        self._cap = capacity
        self._mask = capacity - 1
        self._slots: List[Optional[IORequest]] = [None] * capacity
        self._head = 0  # consumer advances
        self._tail = 0  # producer advances
        self._lock = threading.Lock()
        self._not_empty = threading.Condition(self._lock)
        self._not_full = threading.Condition(self._lock)
        self._closed = False

    def submit(self, req: IORequest) -> bool:
        """Enqueue one SQE. Blocks if full, returns False if closed."""
        with self._not_full:
            while (self._tail - self._head) >= self._cap:
                if self._closed: return False
                self._not_full.wait(timeout=0.05)
            if self._closed: return False
            self._slots[self._tail & self._mask] = req
            self._tail += 1
            self._not_empty.notify()
            return True

    def submit_batch(self, reqs: List[IORequest]) -> int:
        """Submit N SQEs in one critical section -- amortizes lock overhead.
        io_uring's key win: one io_uring_enter() submits an entire batch."""
        submitted = 0
        with self._not_full:
            for req in reqs:
                while (self._tail - self._head) >= self._cap:
                    if self._closed: return submitted
                    self._not_full.wait(timeout=0.05)
                self._slots[self._tail & self._mask] = req
                self._tail += 1
                submitted += 1
            self._not_empty.notify_all()
        return submitted

    def consume(self, timeout: float = 0.1) -> Optional[IORequest]:
        """Dequeue one SQE (worker/kernel side)."""
        with self._not_empty:
            while self._head == self._tail:
                if self._closed: return None
                self._not_empty.wait(timeout=timeout)
                if self._head == self._tail: return None
            req = self._slots[self._head & self._mask]
            self._slots[self._head & self._mask] = None
            self._head += 1
            self._not_full.notify()
            return req

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._not_empty.notify_all()
            self._not_full.notify_all()

# ===================================================================
# Section 3: Async I/O Engine
# ===================================================================

class AsyncIOEngine:
    """Simulated io_uring engine with worker threads and completion callbacks.

    Flow: App --submit--> [SQ Ring] --consume--> Workers --post--> [CQ] --reap--> App
    In real io_uring, "workers" are kernel I/O threads.
    """
    def __init__(self, sq_size: int = 256, num_workers: int = 4):
        self._sq = RingBuffer(sq_size)
        self._cq: List[IOCompletion] = []
        self._cq_lock = threading.Lock()
        self._num_workers = num_workers
        self._workers: List[threading.Thread] = []
        self._running = False
        self._ops_completed = 0
        self._total_latency_ns = 0

    def start(self) -> None:
        self._running = True
        for i in range(self._num_workers):
            t = threading.Thread(target=self._worker_loop,
                                 name=f"io-worker-{i}", daemon=True)
            self._workers.append(t); t.start()

    def submit(self, req: IORequest) -> bool:
        return self._sq.submit(req)

    def submit_batch(self, reqs: List[IORequest]) -> int:
        return self._sq.submit_batch(reqs)

    def reap_completions(self) -> List[IOCompletion]:
        """Harvest all available CQEs (non-blocking)."""
        with self._cq_lock:
            out = list(self._cq); self._cq.clear(); return out

    def wait_completions(self, count: int, timeout: float = 5.0) -> List[IOCompletion]:
        """Block until at least `count` completions are available."""
        deadline = time.monotonic() + timeout
        reaped: List[IOCompletion] = []
        while len(reaped) < count and time.monotonic() < deadline:
            reaped.extend(self.reap_completions())
            if len(reaped) < count: time.sleep(0.0005)
        return reaped

    def shutdown(self) -> None:
        self._sq.close(); self._running = False
        for t in self._workers: t.join(timeout=2.0)
        self._workers.clear()

    def _worker_loop(self) -> None:
        """Drain SQ, execute I/O, post to CQ, fire callbacks."""
        while self._running:
            req = self._sq.consume(timeout=0.05)
            if req is None: continue
            t0 = time.perf_counter_ns()
            # Execute the actual I/O
            if req.op == IORequest.OP_WRITE:
                result = self._do_write(req)
            elif req.op == IORequest.OP_READ:
                result = self._do_read(req)
            elif req.op == IORequest.OP_FSYNC:
                result = self._do_fsync(req)
            else:
                result = -22  # -EINVAL
            elapsed_ns = time.perf_counter_ns() - t0
            cqe = IOCompletion(req.user_data, result, elapsed_ns, req.callback)
            with self._cq_lock:
                self._cq.append(cqe)
                self._ops_completed += 1
                self._total_latency_ns += elapsed_ns
            if cqe.callback is not None:
                try: cqe.callback(cqe)
                except Exception: pass  # don't let bad callbacks kill workers

    @staticmethod
    def _do_write(req: IORequest) -> int:
        try: os.lseek(req.fd, req.offset, os.SEEK_SET); return os.write(req.fd, req.data)
        except OSError as e: return -e.errno

    @staticmethod
    def _do_read(req: IORequest) -> int:
        try: os.lseek(req.fd, req.offset, os.SEEK_SET); return len(os.read(req.fd, req.length))
        except OSError as e: return -e.errno

    @staticmethod
    def _do_fsync(req: IORequest) -> int:
        try: os.fsync(req.fd); return 0
        except OSError as e: return -e.errno

# ===================================================================
# Section 4: Benchmarks
# ===================================================================

def _tmpfile(size: int = 0) -> Tuple[int, str]:
    fd, path = tempfile.mkstemp(prefix="io_bench_")
    if size > 0: os.write(fd, b'\x00' * size); os.lseek(fd, 0, os.SEEK_SET)
    return fd, path

def benchmark_sync_io(num_ops: int = 2000, chunk: int = 512) -> Dict[str, Any]:
    """Synchronous write: one write() syscall per operation, sequential."""
    fd, path = _tmpfile(); data = os.urandom(chunk); lats: List[int] = []
    t_start = time.perf_counter()
    for i in range(num_ops):
        t0 = time.perf_counter_ns()
        os.lseek(fd, (i % 512) * chunk, os.SEEK_SET); os.write(fd, data)
        lats.append(time.perf_counter_ns() - t0)
    elapsed = time.perf_counter() - t_start
    os.close(fd); os.unlink(path)
    return {"elapsed_s": elapsed, "ops_per_sec": num_ops / elapsed,
            "p50_us": statistics.median(lats) / 1000,
            "p99_us": sorted(lats)[int(num_ops * 0.99)] / 1000}

def benchmark_async_io(num_ops: int = 2000, chunk: int = 512,
                       workers: int = 4, batch_sz: int = 32) -> Dict[str, Any]:
    """Async engine: batch-submit writes, workers process concurrently."""
    fd, path = _tmpfile(); data = os.urandom(chunk)
    engine = AsyncIOEngine(sq_size=256, num_workers=workers); engine.start()
    t_start = time.perf_counter()
    for bs in range(0, num_ops, batch_sz):
        be = min(bs + batch_sz, num_ops)
        engine.submit_batch([
            IORequest(IORequest.OP_WRITE, fd, data,
                      ((bs + j) % 512) * chunk, chunk, user_data=bs + j)
            for j in range(be - bs)])
    completions = engine.wait_completions(num_ops, timeout=10.0)
    elapsed = time.perf_counter() - t_start
    engine.shutdown(); os.close(fd); os.unlink(path)
    clats = [c.latency_ns for c in completions] or [0]
    return {"elapsed_s": elapsed, "ops_per_sec": len(completions) / max(elapsed, 1e-9),
            "p50_us": statistics.median(clats) / 1000,
            "p99_us": sorted(clats)[int(len(clats) * 0.99)] / 1000,
            "workers": workers}

def benchmark_callbacks(num_ops: int = 2000, chunk: int = 512) -> Dict[str, Any]:
    """Measure completion callback overhead."""
    fd, path = _tmpfile(); data = os.urandom(chunk)
    counter = {"n": 0}; lk = threading.Lock()
    def on_done(cqe):
        with lk: counter["n"] += 1
    engine = AsyncIOEngine(sq_size=256, num_workers=4); engine.start()
    t_start = time.perf_counter()
    for i in range(num_ops):
        engine.submit(IORequest(IORequest.OP_WRITE, fd, data,
                                (i % 512) * chunk, chunk, i, on_done))
    engine.wait_completions(num_ops, timeout=10.0)
    elapsed = time.perf_counter() - t_start
    engine.shutdown(); os.close(fd); os.unlink(path)
    return {"elapsed_s": elapsed, "callbacks_fired": counter["n"],
            "ops_per_sec": num_ops / max(elapsed, 1e-9)}

# ===================================================================
# Section 5: Main
# ===================================================================

def _fmt(label: str, r: Dict[str, Any]) -> None:
    print(f"  {label}")
    print(f"    Throughput : {r['ops_per_sec']:>10,.0f} ops/s")
    print(f"    Wall time  : {r['elapsed_s']*1000:>10.1f} ms")
    if "p50_us" in r: print(f"    p50 latency: {r['p50_us']:>10.1f} us")
    if "p99_us" in r: print(f"    p99 latency: {r['p99_us']:>10.1f} us")
    if "callbacks_fired" in r: print(f"    Callbacks  : {r['callbacks_fired']:>10,d}")

def main() -> None:
    N, CHUNK = 4000, 512
    print("=" * 65)
    print("  Capstone: Async I/O Engine with Ring Buffer")
    print("=" * 65)

    # -- Smoke test --
    print("\n[0] Smoke test: write + read-back via async engine")
    fd, path = _tmpfile(size=4096)
    eng = AsyncIOEngine(sq_size=64, num_workers=2); eng.start()
    payload = b"HFT_TICK_DATA_1234567890"
    eng.submit(IORequest(IORequest.OP_WRITE, fd, payload, 0, len(payload), 1))
    cqes = eng.wait_completions(1, timeout=3.0)
    assert len(cqes) == 1 and cqes[0].result == len(payload), "Write failed"
    eng.submit(IORequest(IORequest.OP_READ, fd, b"", 0, len(payload), 2))
    cqes = eng.wait_completions(1, timeout=3.0)
    assert len(cqes) == 1 and cqes[0].result == len(payload), "Read failed"
    os.lseek(fd, 0, os.SEEK_SET)
    assert os.read(fd, len(payload)) == payload, "Data mismatch"
    eng.shutdown(); os.close(fd); os.unlink(path)
    print("  [PASS] Write + read-back verified")

    # -- Benchmarks --
    print(f"\n[1] Synchronous I/O ({N} writes x {CHUNK}B)")
    sync_r = benchmark_sync_io(N, CHUNK)
    _fmt("Sync (sequential writes)", sync_r)

    print(f"\n[2] Async I/O Engine ({N} writes x {CHUNK}B)")
    async_rs = {}
    for w in [1, 2, 4]:
        r = benchmark_async_io(N, CHUNK, workers=w, batch_sz=32)
        async_rs[w] = r
        _fmt(f"Async ({w} workers, batch=32)", r)

    print(f"\n[3] Callback overhead ({N} writes with completion callbacks)")
    _fmt("Async + callbacks (4 workers)", benchmark_callbacks(N, CHUNK))

    # -- Comparison --
    best = max(async_rs.values(), key=lambda r: r["ops_per_sec"])
    speedup = best["ops_per_sec"] / max(sync_r["ops_per_sec"], 1)
    print(f"\n{'=' * 65}")
    print(f"  Async vs Sync speedup: {speedup:.2f}x")
    print(f"  Sync  p99: {sync_r['p99_us']:.1f} us  |  Async p99: {best['p99_us']:.1f} us")
    print(f"{'=' * 65}")

    print("""
  KEY TAKEAWAYS FOR HFT SYSTEMS
  -------------------------------------------------------
  1. BATCHING AMORTIZES OVERHEAD: One submit_batch() enqueues N requests in a
     single lock acquisition. Real io_uring does this with one syscall. HFT
     audit logging batches ticks per io_uring_enter() call.

  2. DECOUPLING I/O FROM CRITICAL PATH: The trading thread never blocks on
     write(). It posts to the SQ and returns to processing market data.
     Hot-path p99 drops from "disk latency" to "ring enqueue time."

  3. COMPLETION-DRIVEN DESIGN: Callbacks notify the app when an operation
     finishes without polling. Real io_uring supports eventfd/epoll integration.

  4. WORKER COUNT TUNING: More workers help throughput but add contention on
     the ring. Production io_uring avoids this -- the kernel processes SQEs in
     order with no inter-thread contention. SQPOLL pins a kernel thread to a core.

  5. RING SIZE = POWER OF 2: Masking (index & (size-1)) replaces modulo. This
     is universal in HFT circular buffers for market data, order queues, and
     logging rings.
""")

if __name__ == "__main__":
    main()
