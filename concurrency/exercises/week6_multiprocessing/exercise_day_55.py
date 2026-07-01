"""
Exercise -- Day 55: Shared Memory Advanced
===========================================
Explore multiprocessing.shared_memory for zero-copy IPC.  SharedMemory
allocates named OS-level memory blocks that any process can attach to by
name, avoiding pickle serialization entirely.

1. Answer the five quiz questions.  2. Complete the three exercises (TODO).
3. Compare with solutions at the bottom.  4. Run: python exercise_day_39.py
"""

import struct
import time
import multiprocessing
from multiprocessing import shared_memory, Process, Queue
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================================
# QUIZ SECTION
# ============================================================================
# Q1: Which statement about SharedMemory is TRUE?
#   A) It automatically serializes Python objects into the shared block.
#   B) It allocates a named memory block accessible by any process that
#      knows its name.
#   C) It can only be used between a parent and its direct children.
#   D) It requires the posix_ipc third-party library on Linux.
#
# Q2: What does "zero-copy" mean for shared memory arrays?
#   A) The OS copies memory pages lazily on first write.
#   B) Data is compressed so the effective copy cost is zero.
#   C) Multiple processes read/write the same physical memory without
#      copying data between address spaces.
#   D) The garbage collector never copies the array during compaction.
#
# Q3: When you call shm.close(), what happens?
#   A) The shared memory block is destroyed immediately.
#   B) The process detaches; the block persists until shm.unlink().
#   C) All attached processes are terminated.
#   D) Data in the block is flushed to disk.
#
# Q4: Why is SharedMemory faster than Queue for large numeric arrays?
#   A) Queue uses UDP sockets which add network overhead.
#   B) Queue must pickle objects, copying every byte; SharedMemory avoids
#      serialization entirely.
#   C) SharedMemory compresses data with LZ4 automatically.
#   D) Queue is single-threaded while SharedMemory is multi-threaded.
#
# Q5: What happens if one process writes while another reads, no sync?
#   A) Python raises ConcurrentAccessError.
#   B) The OS kernel serializes accesses automatically.
#   C) You may get torn reads -- partially old, partially new data.
#   D) The reader is blocked until the writer finishes.

# QUIZ ANSWERS
# Q1: B -- Named OS-level block, no automatic serialization.
# Q2: C -- Same physical pages, no cross-address-space copy.
# Q3: B -- close() detaches; unlink() destroys.
# Q4: B -- Queue pickles; SharedMemory operates on raw bytes.
# Q5: C -- No built-in locking; torn reads are possible.

# ============================================================================
# EXERCISE 1 -- Basic SharedMemory: store and retrieve an array of doubles
# ============================================================================
# Create a SharedMemory block for 10 doubles.  In a child process, write
# squares of 0..9 using struct.pack_into.  In the parent, read them back
# with struct.unpack_from and return as a list.  Clean up properly.

def exercise_1_basic_shared_doubles():
    pass  # TODO

# ============================================================================
# EXERCISE 2 -- Zero-copy running statistics with a shared header
# ============================================================================
# Layout (32 bytes): count "Q" | total "d" | min "d" | max "d"
# Spawn 4 children.  Each generates 1000 random ints in [1,100] (seed =
# process index) and updates the header under a multiprocessing.Lock.
# Return {"count": ..., "total": ..., "min": ..., "max": ...}.

def exercise_2_zero_copy_stats():
    pass  # TODO

# ============================================================================
# EXERCISE 3 -- Queue vs SharedMemory performance comparison
# ============================================================================
# Payload: 100_000 doubles (float(i)).  METHOD A: send packed bytes through
# a Queue, child unpacks + sums, returns sum via result Queue.  METHOD B:
# write into SharedMemory, child reads + sums, writes sum into a second
# small SharedMemory block, signals via Event.  Measure wall time for each.
# Return {"queue_time", "shm_time", "queue_sum", "shm_sum"}.

def exercise_3_queue_vs_shm_perf():
    pass  # TODO

# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def _sol1_child(shm_name):
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    try:
        for i in range(10):
            struct.pack_into("d", shm.buf, i * 8, float(i * i))
    finally:
        shm.close()

def solution_1():
    shm = shared_memory.SharedMemory(create=True, size=10 * 8)
    try:
        p = Process(target=_sol1_child, args=(shm.name,))
        p.start()
        p.join()
        return [struct.unpack_from("d", shm.buf, i * 8)[0] for i in range(10)]
    finally:
        shm.close()
        shm.unlink()

def _sol2_child(shm_name, lock, seed):
    import random
    rng = random.Random(seed)
    values = [rng.randint(1, 100) for _ in range(1000)]
    shm = shared_memory.SharedMemory(name=shm_name, create=False)
    fmt = "Qddd"
    try:
        for v in values:
            fv = float(v)
            with lock:
                count, total, mn, mx = struct.unpack_from(fmt, shm.buf, 0)
                count += 1
                total += fv
                mn = fv if count == 1 or fv < mn else mn
                mx = fv if count == 1 or fv > mx else mx
                struct.pack_into(fmt, shm.buf, 0, count, total, mn, mx)
    finally:
        shm.close()

def solution_2():
    fmt = "Qddd"
    shm = shared_memory.SharedMemory(create=True, size=struct.calcsize(fmt))
    struct.pack_into(fmt, shm.buf, 0, 0, 0.0, float("inf"), float("-inf"))
    lock = multiprocessing.Lock()
    workers = []
    for seed in range(4):
        p = Process(target=_sol2_child, args=(shm.name, lock, seed))
        p.start()
        workers.append(p)
    for p in workers:
        p.join()
    count, total, mn, mx = struct.unpack_from(fmt, shm.buf, 0)
    shm.close()
    shm.unlink()
    return {"count": count, "total": total, "min": mn, "max": mx}

def _sol3_queue_child(data_q, result_q):
    raw = data_q.get()
    n = len(raw) // 8
    result_q.put(sum(struct.unpack(f"{n}d", raw)))

def _sol3_shm_child(shm_data_name, shm_result_name, n, event):
    shm_data = shared_memory.SharedMemory(name=shm_data_name, create=False)
    shm_result = shared_memory.SharedMemory(name=shm_result_name, create=False)
    try:
        total = sum(struct.unpack_from(f"{n}d", shm_data.buf, 0))
        struct.pack_into("d", shm_result.buf, 0, total)
        event.set()
    finally:
        shm_data.close()
        shm_result.close()

def solution_3():
    n = 100_000
    packed = struct.pack(f"{n}d", *[float(i) for i in range(n)])
    # METHOD A: Queue
    data_q, result_q = Queue(), Queue()
    t0 = time.perf_counter()
    p = Process(target=_sol3_queue_child, args=(data_q, result_q))
    p.start()
    data_q.put(packed)
    queue_sum = result_q.get()
    p.join()
    queue_time = time.perf_counter() - t0
    # METHOD B: SharedMemory
    shm_data = shared_memory.SharedMemory(create=True, size=n * 8)
    shm_result = shared_memory.SharedMemory(create=True, size=8)
    event = multiprocessing.Event()
    t0 = time.perf_counter()
    shm_data.buf[:n * 8] = packed
    p = Process(target=_sol3_shm_child,
                args=(shm_data.name, shm_result.name, n, event))
    p.start()
    event.wait()
    shm_sum = struct.unpack_from("d", shm_result.buf, 0)[0]
    p.join()
    shm_time = time.perf_counter() - t0
    shm_data.close(); shm_data.unlink()
    shm_result.close(); shm_result.unlink()
    return {"queue_time": queue_time, "shm_time": shm_time,
            "queue_sum": queue_sum, "shm_sum": shm_sum}

# ============================================================================
if __name__ == "__main__":
    print("=" * 60)
    print("Solution 1 -- Basic SharedMemory doubles")
    r1 = solution_1()
    print(f"  Squares 0..9: {r1}")
    assert r1 == [float(i * i) for i in range(10)]
    print("  PASSED\n")

    print("Solution 2 -- Zero-copy running statistics")
    r2 = solution_2()
    print(f"  count={r2['count']}  total={r2['total']}  "
          f"min={r2['min']}  max={r2['max']}")
    assert r2["count"] == 4000
    print("  PASSED\n")

    print("Solution 3 -- Queue vs SharedMemory performance")
    r3 = solution_3()
    print(f"  Queue : {r3['queue_time']:.4f}s  sum={r3['queue_sum']:.1f}")
    print(f"  SHM   : {r3['shm_time']:.4f}s  sum={r3['shm_sum']:.1f}")
    assert abs(r3["queue_sum"] - r3["shm_sum"]) < 1.0
    print(f"  Speedup: {r3['queue_time'] / r3['shm_time']:.2f}x")
    print("  PASSED")
