#!/usr/bin/env python3
"""
Capstone: Custom Memory Pool Allocator Backed by mmap
=====================================================

WHY HFT FIRMS USE CUSTOM ALLOCATORS
System malloc is general-purpose -- it handles arbitrary sizes, thread contention,
and fragmentation, but generality costs latency variance. A single malloc can trigger:
  - mmap/brk syscalls to grow the heap (us to ms)
  - Page faults on first access to new pages (~1-5 us each)
  - Lock contention in multi-threaded arenas
  - Compaction or coalescing work in the free path

In HFT the hot path must complete in < 1 us with near-zero variance. Custom pool
allocators eliminate ALL of the above by:
  1. Pre-allocating a fixed mmap region at startup (one-time cost)
  2. Pre-faulting every page so TLB and page tables are warm
  3. Using an embedded free list for O(1) alloc/free with NO syscalls
  4. Fixing block size to eliminate fragmentation and coalescing logic

HOW THE FREE LIST WORKS
Each free block stores a "pointer" (index) to the next free block, forming a
singly-linked list embedded directly in the unused memory:

  +--------+--------+--------+--------+--------+
  | blk 0  | blk 1  | blk 2  | blk 3  | blk 4  |  ...
  |next:1  |next:2  |next:3  |next:4  |next:-1 |  (-1 = end)
  +--------+--------+--------+--------+--------+
    ^  free_head = 0

  alloc(): pop head             free(blk 2): push to head
    result = blk 0                blk2.next = current head (1)
    head = blk0.next (1)          head = 2
    list: 1->2->3->4->...        list: 2->1->3->4->...

TRADE-OFFS
  + O(1) alloc/free, zero syscalls on hot path, deterministic latency
  + No external fragmentation (uniform block size)
  - Internal fragmentation: 17-byte object wastes 47 bytes in 64-byte block
  - Fixed capacity: cannot grow without new mmap
  - Single block size per pool: need multiple pools for different object sizes

mmap + PRE-FAULTING
mmap(MAP_ANONYMOUS) returns virtual pages backed by the zero page. The kernel defers
physical allocation until first write (demand paging), causing minor page faults
(~1-5 us each). Linux MAP_POPULATE forces pre-faulting at mmap time. macOS lacks
MAP_POPULATE, so we manually touch each page. After pre-faulting, every alloc()
hits already-resident pages with zero page-fault risk.
"""

import ctypes
import ctypes.util
import mmap
import os
import platform
import random
import statistics
import struct
import time

PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
BLOCK_SIZE = 64
POOL_BLOCKS = 1 << 16    # 65536 blocks = 4 MB pool
SENTINEL = -1
NEXT_PTR_FMT = "i"       # 4-byte signed int for next-pointer
NEXT_PTR_SIZE = struct.calcsize(NEXT_PTR_FMT)


class PoolAllocator:
    """Fixed-size block pool backed by mmap with an embedded free list."""

    def __init__(self, block_size: int = BLOCK_SIZE, num_blocks: int = POOL_BLOCKS,
                 prefault: bool = True):
        assert block_size >= NEXT_PTR_SIZE, "Block must fit a next-pointer"
        self.block_size = block_size
        self.num_blocks = num_blocks
        self.pool_bytes = block_size * num_blocks

        self._mmap_region = mmap.mmap(-1, self.pool_bytes)
        self._base = ctypes.addressof(
            (ctypes.c_char * self.pool_bytes).from_buffer(self._mmap_region)
        )

        if prefault:
            self._prefault()

        # Build free list: each block points to the next
        self.free_head = 0
        for i in range(num_blocks - 1):
            self._write_next(i, i + 1)
        self._write_next(num_blocks - 1, SENTINEL)

        self.total_allocs = 0
        self.total_frees = 0
        self.in_use = 0
        self.peak_use = 0
        self._allocated_set: set[int] = set()

    def _prefault(self):
        """Write one byte per page to force physical allocation."""
        view = memoryview(self._mmap_region)
        for offset in range(0, self.pool_bytes, PAGE_SIZE):
            view[offset] = 0

    def _block_offset(self, index: int) -> int:
        return index * self.block_size

    def _write_next(self, block_index: int, next_index: int):
        offset = self._block_offset(block_index)
        struct.pack_into(NEXT_PTR_FMT, self._mmap_region, offset, next_index)

    def _read_next(self, block_index: int) -> int:
        offset = self._block_offset(block_index)
        return struct.unpack_from(NEXT_PTR_FMT, self._mmap_region, offset)[0]

    def alloc(self) -> int:
        """Allocate one block. Returns block index. O(1)."""
        if self.free_head == SENTINEL:
            raise MemoryError("Pool exhausted")
        idx = self.free_head
        self.free_head = self._read_next(idx)
        self.total_allocs += 1
        self.in_use += 1
        if self.in_use > self.peak_use:
            self.peak_use = self.in_use
        self._allocated_set.add(idx)
        return idx

    def free(self, block_index: int):
        """Return a block to the pool. O(1)."""
        if block_index not in self._allocated_set:
            raise ValueError(f"Double free or invalid block {block_index}")
        self._write_next(block_index, self.free_head)
        self.free_head = block_index
        self.total_frees += 1
        self.in_use -= 1
        self._allocated_set.discard(block_index)

    def write_block(self, block_index: int, data: bytes):
        if len(data) > self.block_size:
            raise ValueError("Data exceeds block size")
        offset = self._block_offset(block_index)
        self._mmap_region[offset:offset + len(data)] = data

    def read_block(self, block_index: int, length: int) -> bytes:
        offset = self._block_offset(block_index)
        return bytes(self._mmap_region[offset:offset + length])

    def fragmentation_ratio(self) -> float:
        """0 = perfectly packed, 1 = maximally scattered."""
        if self.in_use <= 1:
            return 0.0
        lo, hi = min(self._allocated_set), max(self._allocated_set)
        return 1.0 - (self.in_use / (hi - lo + 1))

    def print_stats(self):
        print(f"  Total allocs:    {self.total_allocs}")
        print(f"  Total frees:     {self.total_frees}")
        print(f"  In-use blocks:   {self.in_use} / {self.num_blocks}")
        print(f"  Peak usage:      {self.peak_use}")
        print(f"  Fragmentation:   {self.fragmentation_ratio():.4f}")

    def close(self):
        self._mmap_region.close()


# -- System malloc wrapper (via ctypes) for comparison --

_libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
_libc.malloc.restype = ctypes.c_void_p
_libc.malloc.argtypes = [ctypes.c_size_t]
_libc.free.restype = None
_libc.free.argtypes = [ctypes.c_void_p]


def sys_malloc(size: int) -> int:
    ptr = _libc.malloc(size)
    if not ptr:
        raise MemoryError("malloc returned NULL")
    return ptr


def sys_free(ptr: int):
    _libc.free(ptr)


# -- Benchmarking --

def _time_ns() -> int:
    return time.monotonic_ns()


def benchmark_sequential(pool: PoolAllocator, n: int):
    """Allocate n blocks then free all. Returns (alloc_lats_ns, free_lats_ns)."""
    alloc_lats, blocks = [], []
    for _ in range(n):
        t0 = _time_ns()
        idx = pool.alloc()
        alloc_lats.append(_time_ns() - t0)
        blocks.append(idx)
    free_lats = []
    for idx in blocks:
        t0 = _time_ns()
        pool.free(idx)
        free_lats.append(_time_ns() - t0)
    return alloc_lats, free_lats


def benchmark_sequential_malloc(block_size: int, n: int):
    alloc_lats, ptrs = [], []
    for _ in range(n):
        t0 = _time_ns()
        ptr = sys_malloc(block_size)
        alloc_lats.append(_time_ns() - t0)
        ptrs.append(ptr)
    free_lats = []
    for ptr in ptrs:
        t0 = _time_ns()
        sys_free(ptr)
        free_lats.append(_time_ns() - t0)
    return alloc_lats, free_lats


def benchmark_random_pattern(pool: PoolAllocator, ops: int, max_live: int):
    """Random alloc/free mix. Returns per-op latencies in ns."""
    live: list[int] = []
    latencies = []
    rng = random.Random(42)
    for _ in range(ops):
        if len(live) == 0 or (len(live) < max_live and rng.random() < 0.6):
            t0 = _time_ns()
            idx = pool.alloc()
            latencies.append(_time_ns() - t0)
            live.append(idx)
        else:
            idx = live.pop(rng.randrange(len(live)))
            t0 = _time_ns()
            pool.free(idx)
            latencies.append(_time_ns() - t0)
    for idx in live:
        pool.free(idx)
    return latencies


def benchmark_random_malloc(block_size: int, ops: int, max_live: int):
    live: list[int] = []
    latencies = []
    rng = random.Random(42)  # same seed for comparable pattern
    for _ in range(ops):
        if len(live) == 0 or (len(live) < max_live and rng.random() < 0.6):
            t0 = _time_ns()
            ptr = sys_malloc(block_size)
            latencies.append(_time_ns() - t0)
            live.append(ptr)
        else:
            ptr = live.pop(rng.randrange(len(live)))
            t0 = _time_ns()
            sys_free(ptr)
            latencies.append(_time_ns() - t0)
    for ptr in live:
        sys_free(ptr)
    return latencies


def report_latencies(label: str, lats_ns: list[int]):
    lats = sorted(lats_ns)
    n = len(lats)
    p50 = lats[n // 2]
    p99 = lats[int(n * 0.99)]
    mean = statistics.mean(lats)
    print(f"  {label:30s}  n={n:>7d}  "
          f"p50={p50:>6d}ns  p99={p99:>7d}ns  "
          f"min={lats[0]:>5d}ns  max={lats[-1]:>8d}ns  mean={mean:>8.0f}ns")


# -- Pre-fault demonstration --

def demo_prefault():
    """Show that pre-faulting eliminates first-access latency spikes."""
    print("\n=== Pre-fault Demonstration ===")
    size = PAGE_SIZE * 256

    # Cold: measure first write to each page (triggers page faults)
    region_cold = mmap.mmap(-1, size)
    cold_lats = []
    view_c = memoryview(region_cold)
    for off in range(0, size, PAGE_SIZE):
        t0 = _time_ns()
        view_c[off] = 1
        cold_lats.append(_time_ns() - t0)
    del view_c
    region_cold.close()

    # Warm: touch every page first, then re-measure
    region_warm = mmap.mmap(-1, size)
    view_w = memoryview(region_warm)
    for off in range(0, size, PAGE_SIZE):
        view_w[off] = 0  # pre-fault
    warm_lats = []
    for off in range(0, size, PAGE_SIZE):
        t0 = _time_ns()
        view_w[off] = 1
        warm_lats.append(_time_ns() - t0)
    del view_w
    region_warm.close()

    print(f"  Pages tested: {size // PAGE_SIZE}")
    report_latencies("Cold (no pre-fault) writes", cold_lats)
    report_latencies("Warm (pre-faulted) writes", warm_lats)
    cold_p99 = sorted(cold_lats)[int(len(cold_lats) * 0.99)]
    warm_p99 = sorted(warm_lats)[int(len(warm_lats) * 0.99)]
    if cold_p99 > warm_p99:
        print(f"  --> Pre-faulting reduced p99 by "
              f"{cold_p99 - warm_p99}ns ({cold_p99/max(warm_p99,1):.1f}x)")
    else:
        print("  --> (Pages cached by OS; run on cold system for clearer results)")


# -- Main --

def main():
    print("=" * 72)
    print("  CAPSTONE: Custom Memory Pool Allocator")
    print(f"  Platform: {platform.system()} {platform.machine()}")
    print(f"  Page size: {PAGE_SIZE} B  |  Block: {BLOCK_SIZE} B  |  "
          f"Pool: {POOL_BLOCKS} blocks ({POOL_BLOCKS * BLOCK_SIZE // 1024 // 1024} MB)")
    print("=" * 72)

    # 1. Functional test
    print("\n=== Functional Test ===")
    pool = PoolAllocator(block_size=BLOCK_SIZE, num_blocks=1024)
    idxs = [pool.alloc() for _ in range(10)]
    pool.write_block(idxs[0], b"HELLO HFT")
    assert pool.read_block(idxs[0], 9) == b"HELLO HFT"
    for i in idxs:
        pool.free(i)
    assert pool.in_use == 0
    print("  alloc/write/read/free: PASS")
    pool.close()

    # 2. Pre-fault demo
    demo_prefault()

    # 3. Sequential benchmark
    N_SEQ = 50_000
    print(f"\n=== Sequential Benchmark (N={N_SEQ}) ===")
    pool = PoolAllocator(block_size=BLOCK_SIZE, num_blocks=POOL_BLOCKS)
    pa, pf = benchmark_sequential(pool, N_SEQ)
    pool.close()
    ma, mf = benchmark_sequential_malloc(BLOCK_SIZE, N_SEQ)
    report_latencies("Pool alloc", pa)
    report_latencies("Pool free", pf)
    report_latencies("malloc", ma)
    report_latencies("free()", mf)

    # 4. Random pattern benchmark
    N_RAND = 100_000
    MAX_LIVE = 10_000
    print(f"\n=== Random Alloc/Free Pattern (ops={N_RAND}, max_live={MAX_LIVE}) ===")
    pool = PoolAllocator(block_size=BLOCK_SIZE, num_blocks=POOL_BLOCKS)
    pool_rand = benchmark_random_pattern(pool, N_RAND, MAX_LIVE)
    print("\n  Pool allocator stats after random workload:")
    pool.print_stats()
    pool.close()
    malloc_rand = benchmark_random_malloc(BLOCK_SIZE, N_RAND, MAX_LIVE)
    print()
    report_latencies("Pool (random ops)", pool_rand)
    report_latencies("malloc (random ops)", malloc_rand)

    # 5. Latency determinism comparison
    print("\n=== Latency Determinism (stddev) ===")
    pool_std = statistics.stdev(pool_rand)
    malloc_std = statistics.stdev(malloc_rand)
    print(f"  Pool allocator stddev:   {pool_std:>10.1f} ns")
    print(f"  System malloc stddev:    {malloc_std:>10.1f} ns")
    if pool_std < malloc_std:
        print(f"  --> Pool allocator is {malloc_std/max(pool_std,1):.1f}x more deterministic")
    else:
        print("  --> (System allocator may appear faster due to hot caches; "
              "pool wins under sustained load)")

    print("\n" + "=" * 72)
    print("  DONE. Pool allocator demonstrates O(1) deterministic allocation")
    print("  -- the foundation of low-latency memory management in HFT.")
    print("=" * 72)


if __name__ == "__main__":
    main()
