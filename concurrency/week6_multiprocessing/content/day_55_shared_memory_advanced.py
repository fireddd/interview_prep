"""
Day 55: Shared Memory Advanced

Explores multiprocessing.shared_memory (Python 3.8+) for high-performance
inter-process data sharing without serialization overhead.

THEORY
------
Traditional IPC (Queue, Pipe) serializes data with pickle, copies it through
OS buffers, then deserializes on the receiving side.  For large numerical
arrays this copy-serialize-deserialize cycle dominates cost.

multiprocessing.shared_memory allocates a named OS memory region that
multiple processes map into their own address spaces -- zero copy:

    Process A  ---\     /--- Process B
                   v   v
            [ shared memory block ]

Key APIs:

1. SharedMemory(name, create, size)
   - create=True allocates; create=False attaches by name
   - .buf -> memoryview for zero-copy reads/writes
   - .close() unmaps; .unlink() destroys (call unlink exactly once)

2. Zero-copy NumPy arrays
   - np.ndarray(shape, dtype, buffer=shm.buf) gives a NumPy view
     directly over shared memory -- the canonical large-array pattern.

3. Performance hierarchy (large arrays):
   - Shared memory + NumPy:  microseconds  (memcpy speed)
   - multiprocessing.Array:  milliseconds   (ctypes + lock overhead)
   - Queue with pickle:      tens of ms     (serialize + kernel copy)

LIFECYCLE: one process calls unlink(); every process calls close().
Forgetting unlink() leaks OS resources until reboot or resource tracker
cleanup.

    INTERVIEW: "How do you share large arrays between processes without copying?" -->
    Use multiprocessing.shared_memory to allocate a named OS memory region
    that multiple processes mmap into their address spaces.  Wrap it with
    `np.ndarray(shape, dtype, buffer=shm.buf)` for a zero-copy NumPy
    view.  No pickle, no pipe -- both processes read and write the same
    physical pages.  You must coordinate access with a lock or ensure
    readers and writers do not overlap.  One process calls `shm.unlink()`
    to free the OS resource; every process calls `shm.close()`.

    INTERVIEW: "What is the performance hierarchy for sharing data between processes?" -->
    From fastest to slowest: (1) SharedMemory + NumPy view -- microseconds,
    memcpy speed, no serialization.  (2) multiprocessing.Array -- milliseconds,
    ctypes + lock overhead.  (3) Queue with pickle -- tens of milliseconds,
    full serialization plus kernel pipe copy.  Choose based on data size
    and mutation pattern.
"""

import time
import struct
import sys
from multiprocessing import shared_memory, Process, Queue


def _section(title: str) -> None:
    print(f"\n{'=' * 60}\n  {title}\n{'=' * 60}")


# ---------------------------------------------------------------------------
# Demo 1: Raw shared memory with struct packing
# ---------------------------------------------------------------------------

def _writer_raw(shm_name: str, count: int) -> None:
    """Child: write structured records into raw shared memory."""
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    fmt = "if"  # 4-byte int + 4-byte float
    size = struct.calcsize(fmt)
    for i in range(count):
        struct.pack_into(fmt, shm.buf, i * size, i, i * 3.14)
    shm.close()


def _reader_raw(shm_name: str, count: int) -> None:
    """Child: read structured records from raw shared memory."""
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    fmt = "if"
    size = struct.calcsize(fmt)
    results = [struct.unpack_from(fmt, shm.buf, i * size) for i in range(count)]
    print(f"  [reader] first 5: {results[:5]}")
    print(f"  [reader] last  2: {results[-2:]}")
    shm.close()


def demo_shared_memory_raw() -> None:
    """Demonstrate raw shared memory with struct-packed binary data.

    Lowest-level approach: allocate a byte buffer, pack structured
    records with the struct module, read them from another process.
    """
    _section("Demo 1: Raw Shared Memory (struct packing)")

    count = 1000
    rec_size = struct.calcsize("if")
    shm = shared_memory.SharedMemory(create=True, size=count * rec_size)
    print(f"  Created block: name={shm.name!r}, size={shm.size} bytes")

    writer = Process(target=_writer_raw, args=(shm.name, count))
    writer.start()
    writer.join()
    print(f"  Writer finished ({count} records)")

    reader = Process(target=_reader_raw, args=(shm.name, count))
    reader.start()
    reader.join()

    shm.close()
    shm.unlink()
    print("  Block unlinked.")


# ---------------------------------------------------------------------------
# Demo 2: Shared numerical array with parallel fill + reduce
# ---------------------------------------------------------------------------

def _try_numpy():
    try:
        import numpy as np
        return np
    except ImportError:
        return None


def _worker_fill(shm_name: str, shape: tuple, start: int, end: int) -> None:
    """Fill a slice of the shared array with i^2 values."""
    np = _try_numpy()
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    if np is not None:
        arr = np.ndarray(shape, dtype=np.float64, buffer=shm.buf)
        arr[start:end] = np.arange(start, end, dtype=np.float64) ** 2
    else:
        for i in range(start, end):
            struct.pack_into("d", shm.buf, i * 8, float(i * i))
    shm.close()


def _worker_reduce(shm_name: str, shape: tuple, start: int,
                   end: int, result_q) -> None:
    """Sum a slice of the shared array and put result on queue."""
    np = _try_numpy()
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    if np is not None:
        arr = np.ndarray(shape, dtype=np.float64, buffer=shm.buf)
        result_q.put(float(arr[start:end].sum()))
    else:
        total = sum(
            struct.unpack_from("d", shm.buf, i * 8)[0]
            for i in range(start, end)
        )
        result_q.put(total)
    shm.close()


def demo_shared_array() -> None:
    """Shared numerical array: parallel fill then parallel reduce.

    Workers write non-overlapping slices (no lock needed), then
    separate workers sum their slices and return via Queue.
    """
    _section("Demo 2: Shared Numerical Array (parallel fill + reduce)")

    array_len = 100_000
    num_workers = 4
    chunk = array_len // num_workers
    shm = shared_memory.SharedMemory(create=True, size=array_len * 8)
    shape = (array_len,)
    print(f"  Array: {array_len} float64s, {num_workers} workers")

    def make_ranges():
        for w in range(num_workers):
            s = w * chunk
            e = (s + chunk) if w < num_workers - 1 else array_len
            yield s, e

    # Phase 1: parallel fill
    t0 = time.perf_counter()
    procs = []
    for s, e in make_ranges():
        p = Process(target=_worker_fill, args=(shm.name, shape, s, e))
        p.start()
        procs.append(p)
    for p in procs:
        p.join()
    print(f"  Fill: {time.perf_counter() - t0:.4f}s")

    # Spot check
    np = _try_numpy()
    if np is not None:
        arr = np.ndarray(shape, dtype=np.float64, buffer=shm.buf)
        print(f"  Spot check: arr[0]={arr[0]}, arr[99]={arr[99]}, "
              f"arr[999]={arr[999]}")
    else:
        v0 = struct.unpack_from("d", shm.buf, 0)[0]
        v99 = struct.unpack_from("d", shm.buf, 99 * 8)[0]
        print(f"  Spot check: arr[0]={v0}, arr[99]={v99}")

    # Phase 2: parallel reduce
    t0 = time.perf_counter()
    result_q = Queue()
    procs = []
    for s, e in make_ranges():
        p = Process(target=_worker_reduce,
                    args=(shm.name, shape, s, e, result_q))
        p.start()
        procs.append(p)
    for p in procs:
        p.join()
    total = sum(result_q.get() for _ in range(num_workers))
    print(f"  Sum = {total:.0f}  ({time.perf_counter() - t0:.4f}s)")

    shm.close()
    shm.unlink()
    print("  Block freed.")


# ---------------------------------------------------------------------------
# Demo 3: Performance comparison -- shared memory vs Queue
# ---------------------------------------------------------------------------

def _queue_producer(q: Queue, size: int) -> None:
    """Send a large bytearray through a Queue (pickle + kernel copy)."""
    payload = bytearray(size)
    for i in range(min(size, 256)):
        payload[i] = i % 256
    q.put(payload)


def _shm_producer(shm_name: str, size: int) -> None:
    """Write directly into shared memory -- no serialization."""
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    for i in range(min(size, 256)):
        shm.buf[i] = i % 256
    shm.close()


def _shm_consumer(shm_name: str, size: int) -> None:
    """Read from shared memory -- zero copy."""
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    _ = sum(shm.buf[i] for i in range(min(size, 256)))
    shm.close()


def demo_perf_comparison() -> None:
    """Compare transfer speed: shared_memory vs Queue for large payloads.

    Measures time to send a large byte buffer from producer to consumer
    using both mechanisms across several payload sizes.
    """
    _section("Demo 3: Performance Comparison (Shared Memory vs Queue)")

    sizes = [1_000_000, 5_000_000, 10_000_000]
    trials = 3

    print(f"  {'Size':>10}  {'Queue (ms)':>12}  {'SHM (ms)':>12}  {'Speedup':>8}")
    print(f"  {'-'*10}  {'-'*12}  {'-'*12}  {'-'*8}")

    for size in sizes:
        # Queue timing
        qt = []
        for _ in range(trials):
            q = Queue()
            t0 = time.perf_counter()
            p = Process(target=_queue_producer, args=(q, size))
            p.start()
            _ = q.get()
            p.join()
            qt.append(time.perf_counter() - t0)
        avg_q = sum(qt) / trials

        # Shared memory timing
        st = []
        for _ in range(trials):
            shm = shared_memory.SharedMemory(create=True, size=size)
            t0 = time.perf_counter()
            p = Process(target=_shm_producer, args=(shm.name, size))
            p.start()
            p.join()
            _shm_consumer(shm.name, size)
            st.append(time.perf_counter() - t0)
            shm.close()
            shm.unlink()
        avg_s = sum(st) / trials

        speedup = avg_q / avg_s if avg_s > 0 else float("inf")
        print(f"  {size:>10,}  {avg_q*1000:>12.2f}  "
              f"{avg_s*1000:>12.2f}  {speedup:>7.1f}x")

    print("\n  Shared memory avoids pickle serialization and kernel copies.")
    print("  Queue is simpler and fine for small messages.")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("Day 39: Shared Memory Advanced")
    print(f"Python {sys.version}")
    print(f"Platform: {sys.platform}")

    demo_shared_memory_raw()
    demo_shared_array()
    demo_perf_comparison()

    print(f"\n{'=' * 60}\n  All demos complete.\n{'=' * 60}")

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: multiprocessing.shared_memory — named, zero-copy shared
#   memory blocks (3.8+)
#   https://docs.python.org/3/library/multiprocessing.shared_memory.html
# - Python docs: shared ctypes (Value/Array) — synchronized shared-memory
#   objects with a lock
#   https://docs.python.org/3/library/multiprocessing.html#shared-ctypes-objects
# - Python docs: memoryview — zero-copy views over the raw shared buffer
#   https://docs.python.org/3/library/stdtypes.html#memoryview
# =============================================================================
