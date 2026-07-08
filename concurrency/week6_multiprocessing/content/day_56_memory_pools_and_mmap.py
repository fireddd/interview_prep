"""
Day 56: Memory Pools, mmap, and Allocation Strategies
=======================================================

HFT coding interviews test your understanding of allocation overhead.
malloc/free in a hot path adds latency and non-determinism.  This day
covers how to eliminate dynamic allocation using pools, arenas, mmap,
and Python's internal allocator.

=============================================================================
1. WHY ALLOCATION IS SLOW
=============================================================================

    malloc() is NOT free:
      - Searches a free-list or tree for a suitable block.
      - May call mmap/brk to get more pages from the OS.
      - Thread-safe → internal locking (or thread-local caches).
      - Typical cost: ~50-100 ns per malloc.
      - Worst case (contention or mmap): ~1-10 μs.

    free() is NOT free either:
      - Coalesces adjacent free blocks.
      - May call munmap to return pages → TLB shootdown.

    For HFT: 50-100 ns is unacceptable in the critical path.

=============================================================================
2. MEMORY POOLS / ARENA ALLOCATORS
=============================================================================

    PRE-ALLOCATE a large chunk.  Hand out fixed-size blocks from it.

    Memory Pool (fixed-size blocks):
      ┌─────┬─────┬─────┬─────┬─────┬─────┬─────┬─────┐
      │ blk │ blk │ blk │ blk │FREE │FREE │FREE │FREE │
      └─────┴─────┴─────┴─────┴─────┴─────┴─────┴─────┘
                                 ↑
                              free_head

      Allocate: pop from free list.  O(1).
      Free: push onto free list.  O(1).
      No fragmentation (all blocks same size).
      No system calls.  No locking needed (for single-thread pool).

    Arena Allocator (bump pointer):
      ┌──────────────────────────────────────────────────┐
      │  used used used used ████████████ free space      │
      └──────────────────────────────────────────────────┘
                              ↑
                           bump_ptr

      Allocate: advance pointer.  O(1), fastest possible.
      Free: entire arena at once.  Individual frees not supported.
      Use when: you allocate many objects, use them, then discard all.

=============================================================================
3. mmap -- MEMORY-MAPPED FILES
=============================================================================

    mmap maps a file (or anonymous memory) directly into the process
    address space:

      fd = open("data.bin", "rb")
      m = mmap.mmap(fd.fileno(), 0)    # map entire file
      print(m[100:200])                 # read bytes 100-200 (zero-copy)

    WHY mmap for concurrency:
      1. ZERO-COPY: no read() syscall, no copying into user buffer.
      2. SHARED MEMORY: multiple processes can mmap the same file.
         Writes by one process are visible to others.
      3. LAZY LOADING: pages are loaded on-demand (page fault).
      4. OS handles caching via the page cache.

    Anonymous mmap (not backed by a file):
      m = mmap.mmap(-1, size)   # -1 = no file, anonymous mapping

    This is how multiprocessing.shared_memory works internally.

=============================================================================
4. PYTHON'S pymalloc ALLOCATOR
=============================================================================

    Python has its own allocator layered on top of malloc:

    Layer 3:  Object-specific allocators (list, dict, etc.)
    Layer 2:  pymalloc (for objects ≤ 512 bytes)
    Layer 1:  malloc/free (for objects > 512 bytes)
    Layer 0:  OS (mmap/brk)

    pymalloc structure:
      ARENAS (256 KiB each, requested from OS via mmap)
        └── POOLS (4 KiB each, one per size class)
              └── BLOCKS (8, 16, 24, ... 512 bytes)

    Size classes: 8, 16, 24, 32, ... 512 bytes (64 classes).
    A pool manages blocks of ONE size class.

    WHY this matters:
      - Most Python objects are < 512 bytes → pymalloc handles them.
      - pymalloc is fast (pool-based, O(1) alloc/free).
      - Objects > 512 bytes go directly to malloc (slower).
      - Arenas are freed when ALL their pools are empty.

    Per-object overhead:
      int:    28 bytes (for small ints, larger for big ints)
      float:  24 bytes
      str:    49 + len bytes (for ASCII)
      list:   56 + 8*len bytes (pointer array)
      dict:   64 + entries (compact dict since 3.6)
      object: 48 bytes minimum (with __dict__)
"""

import mmap
import time
import os
import sys
import multiprocessing
import struct
import threading


# ---------------------------------------------------------------------------
# Memory Pool implementation
# ---------------------------------------------------------------------------

class MemoryPool:
    """Fixed-size block memory pool.  O(1) allocate and free."""

    def __init__(self, block_size, num_blocks):
        self.block_size = block_size
        self.num_blocks = num_blocks
        self._buffer = bytearray(block_size * num_blocks)
        # Free list: stack of available block indices
        self._free_list = list(range(num_blocks))
        self._allocated = 0

    def allocate(self):
        """Return (offset, memoryview) for a free block, or None if full."""
        if not self._free_list:
            return None
        idx = self._free_list.pop()
        self._allocated += 1
        offset = idx * self.block_size
        return offset, memoryview(self._buffer)[offset:offset + self.block_size]

    def free(self, offset):
        """Return a block to the pool."""
        idx = offset // self.block_size
        self._free_list.append(idx)
        self._allocated -= 1

    @property
    def used(self):
        return self._allocated

    @property
    def available(self):
        return len(self._free_list)


# ---------------------------------------------------------------------------
# Arena Allocator implementation
# ---------------------------------------------------------------------------

class ArenaAllocator:
    """Bump-pointer arena.  Fastest possible allocation.  Free all at once."""

    def __init__(self, size):
        self._buffer = bytearray(size)
        self._size = size
        self._offset = 0

    def allocate(self, nbytes):
        """Allocate nbytes.  Returns memoryview or None if full."""
        if self._offset + nbytes > self._size:
            return None
        start = self._offset
        self._offset += nbytes
        return memoryview(self._buffer)[start:start + nbytes]

    def reset(self):
        """Free everything at once."""
        self._offset = 0

    @property
    def used(self):
        return self._offset

    @property
    def remaining(self):
        return self._size - self._offset


# ---------------------------------------------------------------------------
# Demo 1: Memory pool vs fresh allocation
# ---------------------------------------------------------------------------

def demo_pool_benchmark():
    """Compare memory pool allocation vs list/bytearray creation."""

    print("=" * 65)
    print("DEMO 1: Memory Pool vs Fresh Allocation")
    print("=" * 65)

    block_size = 256
    num_blocks = 10_000
    iterations = num_blocks

    # Pool-based allocation
    pool = MemoryPool(block_size, num_blocks)
    t0 = time.perf_counter()
    offsets = []
    for _ in range(iterations):
        result = pool.allocate()
        if result:
            offsets.append(result[0])
    # Free all
    for off in offsets:
        pool.free(off)
    pool_time = time.perf_counter() - t0

    # Fresh allocation (bytearray)
    t0 = time.perf_counter()
    bufs = []
    for _ in range(iterations):
        bufs.append(bytearray(block_size))
    bufs.clear()
    fresh_time = time.perf_counter() - t0

    pool_ns = (pool_time / iterations) * 1e9
    fresh_ns = (fresh_time / iterations) * 1e9

    print(f"  Block size: {block_size} bytes, Count: {iterations:,}")
    print(f"  Pool alloc+free: {pool_time:.4f}s  ({pool_ns:.0f} ns/op)")
    print(f"  Fresh bytearray: {fresh_time:.4f}s  ({fresh_ns:.0f} ns/op)")

    if pool_ns > 0:
        print(f"  Ratio: fresh is {fresh_ns/pool_ns:.1f}x slower")

    print(f"""
  Pool allocation is O(1): pop from free list.
  Fresh allocation calls pymalloc or malloc, may trigger GC.

  In C/C++ the difference is even larger: pool = ~5 ns, malloc = ~50 ns.

  USE POOLS WHEN:
  - You allocate and free the same type of object frequently.
  - Latency predictability matters (no GC pauses).
  - You know the maximum number of live objects at compile time.
""")


# ---------------------------------------------------------------------------
# Demo 2: Arena allocator
# ---------------------------------------------------------------------------

def demo_arena():
    """Demonstrate bump-pointer arena allocation."""

    print("=" * 65)
    print("DEMO 2: Arena Allocator -- Bump Pointer")
    print("=" * 65)

    arena_size = 1024 * 1024  # 1 MB
    arena = ArenaAllocator(arena_size)

    # Allocate various sizes
    allocations = [64, 128, 256, 512, 1024]
    total_allocated = 0

    for size in allocations:
        buf = arena.allocate(size)
        if buf:
            total_allocated += size
            print(f"  Allocated {size} bytes, used: {arena.used}, "
                  f"remaining: {arena.remaining}")

    # Benchmark: many small allocations
    arena.reset()
    count = 0
    t0 = time.perf_counter()
    while arena.remaining >= 64:
        arena.allocate(64)
        count += 1
    arena_time = time.perf_counter() - t0

    arena_ns = (arena_time / count) * 1e9
    print(f"\n  {count:,} × 64-byte allocations: {arena_time:.4f}s "
          f"({arena_ns:.0f} ns/alloc)")

    # Reset and reuse
    arena.reset()
    buf = arena.allocate(100)
    print(f"  After reset: used={arena.used}, remaining={arena.remaining}")

    print(f"""
  Arena allocation = increment a pointer.  The fastest possible allocator.
  Trade-off: cannot free individual objects, only reset the entire arena.

  USE ARENAS WHEN:
  - Processing a batch of data (allocate → process → discard all).
  - Request-scoped work (one arena per request, reset at end).
  - HFT: one arena per market data message, reset after processing.
""")


# ---------------------------------------------------------------------------
# Demo 3: mmap for shared memory between processes
# ---------------------------------------------------------------------------

def _mmap_writer(mm_name, size):
    """Write data to shared memory via mmap."""
    from multiprocessing import shared_memory
    shm = shared_memory.SharedMemory(name=mm_name)
    buf = shm.buf
    for i in range(min(size, 256)):
        buf[i] = i % 256
    # Write a magic number at the start to signal completion
    struct.pack_into('I', buf, 0, 0xDEADBEEF)
    shm.close()


def demo_mmap_shared_memory():
    """Show mmap-based shared memory between processes."""

    print("=" * 65)
    print("DEMO 3: mmap / Shared Memory Between Processes")
    print("=" * 65)

    # Using multiprocessing.shared_memory (backed by mmap internally)
    from multiprocessing import shared_memory

    size = 4096
    shm = shared_memory.SharedMemory(create=True, size=size)

    try:
        print(f"  Created shared memory: name={shm.name}, size={shm.size}")

        # Write from child process
        p = multiprocessing.Process(target=_mmap_writer, args=(shm.name, size))
        p.start()
        p.join()

        # Read from parent
        magic = struct.unpack_from('I', shm.buf, 0)[0]
        print(f"  Magic from child: 0x{magic:08X}")
        sample = bytes(shm.buf[4:20])
        print(f"  Sample bytes: {list(sample)}")

    finally:
        shm.close()
        shm.unlink()

    # Also show raw mmap
    print(f"\n  Raw mmap (anonymous, not file-backed):")
    m = mmap.mmap(-1, 4096)  # anonymous mmap
    m.write(b"Hello from mmap!")
    m.seek(0)
    print(f"  Read back: {m.read(16)}")
    m.close()

    print(f"""
  mmap advantages for IPC:
  - ZERO-COPY: data is in the page cache, both processes map it.
  - No serialization (pickle) overhead.
  - Works across unrelated processes (via named shared memory).
  - OS handles persistence and caching.

  multiprocessing.shared_memory (Python 3.8+) wraps mmap with a
  clean API.  Use it for large, structured data sharing.

  For small messages, use multiprocessing.Queue or Pipe instead.
""")


# ---------------------------------------------------------------------------
# Demo 4: Object pooling in Python
# ---------------------------------------------------------------------------

class ObjectPool:
    """Generic object pool using a deque as a free list."""

    def __init__(self, factory, initial_size=100):
        self._factory = factory
        self._pool = [factory() for _ in range(initial_size)]
        self._lock = threading.Lock()

    def acquire(self):
        with self._lock:
            if self._pool:
                return self._pool.pop()
        return self._factory()

    def release(self, obj):
        with self._lock:
            self._pool.append(obj)

    @property
    def pool_size(self):
        return len(self._pool)


def demo_object_pool():
    """Show object pooling to avoid repeated creation."""

    print("=" * 65)
    print("DEMO 4: Object Pooling in Python")
    print("=" * 65)

    # Pool of pre-allocated bytearrays
    pool = ObjectPool(lambda: bytearray(1024), initial_size=500)

    iterations = 50_000

    # Pooled allocation
    t0 = time.perf_counter()
    for _ in range(iterations):
        buf = pool.acquire()
        buf[0] = 42  # use it
        pool.release(buf)
    pool_time = time.perf_counter() - t0

    # Fresh allocation
    t0 = time.perf_counter()
    for _ in range(iterations):
        buf = bytearray(1024)
        buf[0] = 42
        del buf
    fresh_time = time.perf_counter() - t0

    pool_ns = (pool_time / iterations) * 1e9
    fresh_ns = (fresh_time / iterations) * 1e9

    print(f"  Iterations: {iterations:,}, Object: bytearray(1024)")
    print(f"  Pooled:  {pool_time:.4f}s  ({pool_ns:.0f} ns/op)")
    print(f"  Fresh:   {fresh_time:.4f}s  ({fresh_ns:.0f} ns/op)")
    print(f"  Pool size after: {pool.pool_size}")

    print(f"""
  Object pooling avoids:
  - Constructor/destructor overhead
  - Memory allocator calls
  - GC pressure (fewer allocations = fewer GC cycles)

  Common in Python:
  - Connection pools (database, HTTP)
  - Buffer pools (network I/O)
  - Worker pools (threading/multiprocessing)
""")


# ---------------------------------------------------------------------------
# Demo 5: pymalloc internals
# ---------------------------------------------------------------------------

def demo_pymalloc():
    """Explore Python's memory allocator and object sizes."""

    print("=" * 65)
    print("DEMO 5: Python Object Sizes and pymalloc")
    print("=" * 65)

    objects = [
        ("int(0)", 0),
        ("int(2**30)", 2**30),
        ("int(2**100)", 2**100),
        ("float(3.14)", 3.14),
        ("True", True),
        ("None", None),
        ("''", ""),
        ("'hello'", "hello"),
        ("'a' * 100", "a" * 100),
        ("b''", b""),
        ("b'hello'", b"hello"),
        ("[]", []),
        ("[1,2,3]", [1, 2, 3]),
        ("list(range(100))", list(range(100))),
        ("{}", {}),
        ("{'a':1}", {"a": 1}),
        ("set()", set()),
        ("()", ()),
        ("(1,2,3)", (1, 2, 3)),
        ("object()", object()),
    ]

    print(f"  {'Object':<25s} {'Size (bytes)':>12s}  {'pymalloc?':>10s}")
    print(f"  {'─' * 25} {'─' * 12}  {'─' * 10}")

    for name, obj in objects:
        size = sys.getsizeof(obj)
        uses_pymalloc = "yes" if size <= 512 else "NO (malloc)"
        print(f"  {name:<25s} {size:>12d}  {uses_pymalloc:>10s}")

    print(f"""
  PYMALLOC BOUNDARY: 512 bytes.
    ≤ 512 bytes: pymalloc (pool-based, O(1), no fragmentation)
    > 512 bytes: raw malloc (system allocator, may be slower)

  This is why list(range(100)) costs 856 bytes for 100 ints:
    56 bytes (list header) + 100 × 8 bytes (pointers) = 856 bytes
    Plus each int is 28 bytes → total ~3656 bytes for 100 numbers.

  INTERVIEW: "What is Python's pymalloc?"
  → A pool-based allocator for objects ≤ 512 bytes.  Uses 256 KiB
  arenas divided into 4 KiB pools, each serving one size class
  (8, 16, 24, ... 512 bytes).  Avoids malloc overhead for most
  Python objects.
""")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 56: MEMORY POOLS, MMAP, AND ALLOCATION STRATEGIES")
    print("*" * 65)
    print()

    demo_pool_benchmark()
    demo_arena()
    demo_mmap_shared_memory()
    demo_object_pool()
    demo_pymalloc()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. MALLOC IS SLOW (~50-100 ns), worse under contention.
       In hot paths, pre-allocate everything.

    2. MEMORY POOL: fixed-size blocks, O(1) alloc/free via free list.
       Use when objects are same-sized and lifecycle is short.

    3. ARENA ALLOCATOR: bump pointer, fastest possible.
       Cannot free individual objects.  Reset entire arena at once.

    4. mmap: maps files/memory into address space.  Zero-copy I/O.
       Use for shared memory between processes without pickling.

    5. OBJECT POOLING: reuse Python objects instead of create/destroy.
       Connection pools, buffer pools, worker pools are all this pattern.

    6. pymalloc: Python's built-in pool for objects ≤ 512 bytes.
       Arenas (256 KiB) → Pools (4 KiB) → Blocks (8-512 bytes).

    7. HFT RULE: zero allocation in the hot path.  Pre-allocate
       everything, use pools, avoid any call that might trigger
       mmap/munmap.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - Python docs: mmap — memory-mapped files and anonymous mappings
#   https://docs.python.org/3/library/mmap.html
# - Python docs: Memory Management (C API) — pymalloc arenas, pools, and the
#   small-object allocator
#   https://docs.python.org/3/c-api/memory.html
# - Linux Kernel docs: HugeTLB Pages — huge pages for large, low-overhead
#   allocations
#   https://docs.kernel.org/admin-guide/mm/hugetlbpage.html
# =============================================================================
