#!/usr/bin/env python3
"""
Day 21: Memory Allocation -- From malloc to Custom Allocators

=============================================================================
THEORY: HOW MEMORY ALLOCATION WORKS
=============================================================================

WHAT HAPPENS WHEN YOU CALL malloc(16)?
======================================

  User calls malloc(16)
       |
       v
  ┌──────────────────────────────────────────────┐
  │  C library allocator (ptmalloc2 / jemalloc)  │
  │                                               │
  │  1. Check thread-local cache / fastbin        │
  │     -> If free chunk available, return it      │
  │        (FAST PATH: ~20-50 ns, no syscall)      │
  │                                               │
  │  2. Check small/large bins for fit            │
  │     -> Split larger chunk if needed            │
  │                                               │
  │  3. If no suitable chunk, extend the heap:     │
  │     a. Small alloc (<128KB): brk() syscall    │
  │     b. Large alloc (>=128KB): mmap() syscall   │
  └──────────────────────────────────────────────┘

brk() vs mmap() THRESHOLD
==========================

  brk() / sbrk():
  ┌─────────────────────────────────────────────────────┐
  │  Extends the "program break" -- the end of the heap │
  │                                                     │
  │  Stack (high)                                       │
  │  ────────────                                       │
  │       ...                                           │
  │  ────────────                                       │
  │  Heap end (brk)  <── brk() moves this UP            │
  │  ██████████████                                     │
  │  ██████████████  Heap grows upward                  │
  │  Heap start                                         │
  │  ────────────                                       │
  │  BSS / Data                                         │
  │  Text (code)                                        │
  └─────────────────────────────────────────────────────┘

  - Used for small allocations (< MMAP_THRESHOLD, default 128 KB)
  - Fast: just increments a pointer
  - Problem: can't return memory to OS if high-address chunks are still live
    (heap can only shrink from the top)

  mmap() for allocation:
  - Used for large allocations (>= 128 KB, tunable via mallopt)
  - Each allocation gets its own VMA (virtual memory area)
  - Can be individually freed back to OS via munmap()
  - Overhead: each mmap is a syscall + VMA + page table entries


FREE LISTS AND BINS (glibc ptmalloc2)
======================================

  When memory is freed, chunks go into bins organized by size:

  ┌─────────────────────────────────────────────────────────┐
  │  FASTBINS (sizes 16-80 bytes, 10 bins)                  │
  │  - Single-linked list (LIFO)                            │
  │  - Never coalesced with neighbors                       │
  │  - Fastest free/malloc path (~20 ns)                    │
  │  - Not thread-safe without locks                        │
  ├─────────────────────────────────────────────────────────┤
  │  SMALLBINS (sizes 16-504 bytes, ~62 bins)               │
  │  - Double-linked list (FIFO)                            │
  │  - Exact size match                                     │
  │  - Coalesced on free                                    │
  ├─────────────────────────────────────────────────────────┤
  │  LARGEBINS (sizes 512+ bytes, 63 bins)                  │
  │  - Sorted by size within each bin                       │
  │  - Best-fit search                                      │
  │  - Coalesced on free                                    │
  ├─────────────────────────────────────────────────────────┤
  │  UNSORTED BIN (single bin, any size)                    │
  │  - Recently freed chunks land here first                │
  │  - Scanned on next malloc before checking other bins    │
  │  - Promotes temporal locality                           │
  └─────────────────────────────────────────────────────────┘


ARENA-BASED ALLOCATION (ptmalloc2)
===================================

  To reduce lock contention in multithreaded programs, ptmalloc2 uses
  multiple "arenas" -- each with its own set of bins and locks.

  Thread 1 ──> Arena 0 (main arena, uses brk)
  Thread 2 ──> Arena 1 (uses mmap for its heap)
  Thread 3 ──> Arena 2 (uses mmap for its heap)
  Thread 4 ──> Arena 0 (falls back if arena limit reached)

  Max arenas = 8 * num_cores (64-bit), 2 * num_cores (32-bit)


ALLOCATOR COMPARISON
=====================

  ┌──────────────┬─────────────────┬─────────────────┬─────────────────┐
  │              │   ptmalloc2     │   jemalloc      │   tcmalloc      │
  │              │   (glibc)       │   (Facebook)    │   (Google)       │
  ├──────────────┼─────────────────┼─────────────────┼─────────────────┤
  │ Thread       │ Arenas with     │ Thread-local    │ Per-thread      │
  │ strategy     │ locks           │ caches (tcache) │ caches          │
  ├──────────────┼─────────────────┼─────────────────┼─────────────────┤
  │ Fragmen-     │ Higher          │ Lower           │ Lower           │
  │ tation       │ (coalescing     │ (size classes,  │ (size classes)  │
  │              │  helps but      │  virtual memory │                 │
  │              │  not enough)    │  based)         │                 │
  ├──────────────┼─────────────────┼─────────────────┼─────────────────┤
  │ Small alloc  │ ~50-100 ns      │ ~20-50 ns       │ ~15-30 ns       │
  │ latency      │                 │                 │                 │
  ├──────────────┼─────────────────┼─────────────────┼─────────────────┤
  │ Users        │ Default Linux   │ Firefox, Redis, │ Chrome, gRPC,   │
  │              │                 │ Facebook        │ TensorFlow      │
  ├──────────────┼─────────────────┼─────────────────┼─────────────────┤
  │ Memory       │ Moderate        │ Good (decay,    │ Good (release   │
  │ return       │ (only from top) │  muzzy pages)   │  rate tunable)  │
  └──────────────┴─────────────────┴─────────────────┴─────────────────┘


KERNEL ALLOCATORS
==================

  BUDDY SYSTEM (physical page allocation):
  ─────────────────────────────────────────
  Manages physical pages in power-of-2 blocks (order 0 = 1 page,
  order 1 = 2 pages, ..., order 10 = 1024 pages = 4 MB).

  Allocation: find smallest block >= requested size, split if needed
  Free: merge (coalesce) with buddy if buddy is also free

        Order 3 (8 pages)
       ┌───────────────────┐
       │                   │
    Split into two order-2 blocks:
       ┌─────────┬─────────┐
       │ Order 2 │ Order 2 │
       │ (alloc) │ (free)  │
       └─────────┴─────────┘
            │
    Split again:
       ┌────┬────┬─────────┐
       │ O1 │ O1 │ Order 2 │
       │(a) │(f) │ (free)  │
       └────┴────┴─────────┘

  On free: if buddy is free, merge back up the tree.

  SLAB ALLOCATOR (kernel object caching):
  ─────────────────────────────────────────
  For frequently allocated kernel objects (inodes, task_structs, etc.):

  ┌─────────────────────────────────────┐
  │  kmem_cache ("task_struct cache")   │
  │                                     │
  │  Slab 1: [obj][obj][obj][obj] FULL  │
  │  Slab 2: [obj][ . ][ . ][obj] PART │
  │  Slab 3: [ . ][ . ][ . ][ . ] FREE │
  └─────────────────────────────────────┘

  - Objects are pre-initialized (constructor called once)
  - Allocation = grab free object from partial slab (~O(1))
  - No fragmentation: all objects same size within a cache


HFT: WHY malloc() IS BANNED ON THE HOT PATH
=============================================

  1. LATENCY VARIANCE: malloc can take 50 ns (fast) or 50,000 ns (slow,
     if it needs brk/mmap syscall, or contends on arena lock)
  2. PAGE FAULTS: new pages from malloc trigger minor faults (~1-10 us)
  3. LOCK CONTENTION: arena locks in ptmalloc2 cause latency spikes
  4. MEMORY FRAGMENTATION: over time, allocation patterns degrade

  HFT solution: pre-allocate all memory at startup using:
  - Memory pools (fixed-size blocks, O(1) alloc/free)
  - Ring buffers (pre-allocated circular arrays)
  - Arena/bump allocators (allocate linearly, free all at once)
  - Object pools (pre-initialized typed objects)


=============================================================================
INTERVIEW Q&A
=============================================================================

Q: What happens when you call malloc(16)?
A: The allocator checks its thread-local cache (tcache/fastbin) for a
   16-byte chunk. If found, it returns immediately (~20 ns). If not, it
   searches the small bins, then the unsorted bin. If no suitable chunk
   exists, it extends the heap via brk() (since 16 < 128KB threshold).
   The returned pointer has 8-16 bytes of metadata (chunk header) before
   the user data. The actual chunk is rounded up to 32 bytes minimum.

Q: What's the difference between brk and mmap for allocation?
A: brk() extends the contiguous heap -- fast but can't return memory to
   the OS unless the TOP of the heap is free. mmap() creates separate
   virtual memory regions -- each can be independently munmap'd back to
   the OS, but each call is a syscall with higher overhead. glibc uses
   brk for allocs < 128KB, mmap for larger ones (tunable).

Q: Why do HFT systems avoid malloc on the hot path?
A: malloc has unbounded worst-case latency: it might need a syscall
   (brk/mmap), might trigger page faults, might contend on allocator
   locks. Even the fast path (~20-50 ns) adds unacceptable jitter.
   HFT systems pre-allocate all memory at startup and use lock-free
   memory pools or bump allocators on the hot path.

Q: Compare jemalloc vs tcmalloc vs ptmalloc2.
A: ptmalloc2 (glibc default) uses arenas with locks -- simple but higher
   contention and fragmentation. jemalloc (Facebook/Redis) uses size
   classes and thread-local caches for lower fragmentation and better
   multithreaded scaling. tcmalloc (Google/Chrome) is similar to jemalloc
   with per-thread caches and a central page heap -- typically the lowest
   latency for small allocations (~15-30 ns). Both jemalloc and tcmalloc
   are drop-in replacements via LD_PRELOAD.

=============================================================================
"""

import os
import sys
import time
import mmap
import ctypes
import ctypes.util
import struct
import platform
import random
import subprocess

PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")


def demo_1_brk_vs_mmap_detection():
    """
    Demo 1: Observe brk/mmap Behavior for Different Allocation Sizes
    ==================================================================
    Allocate memory of various sizes and use /proc/self/maps (Linux)
    or vmmap (macOS) to detect whether brk or mmap was used.
    We also demonstrate the concept via Python's mmap module.
    """
    print("=" * 70)
    print("DEMO 1: brk() vs mmap() Allocation Threshold")
    print("=" * 70)

    print(f"\nPlatform: {platform.system()}")
    print(f"\nTheory: glibc uses brk() for small allocs (<128KB)")
    print(f"        and mmap() for large allocs (>=128KB)")
    print(f"        Threshold is tunable via mallopt(M_MMAP_THRESHOLD, ...)")

    # Demonstrate using ctypes to call malloc directly
    libc_name = ctypes.util.find_library("c")
    if not libc_name:
        print("\n  Could not find libc. Skipping direct malloc demo.")
        return

    libc = ctypes.CDLL(libc_name, use_errno=True)
    libc.malloc.restype = ctypes.c_void_p
    libc.malloc.argtypes = [ctypes.c_size_t]
    libc.free.argtypes = [ctypes.c_void_p]

    sizes = [16, 256, 1024, 64 * 1024, 128 * 1024, 256 * 1024,
             1024 * 1024, 4 * 1024 * 1024]

    print(f"\n  {'Size':>12}  {'Expected mechanism':>20}  {'Pointer':>18}")
    print(f"  {'-'*12}  {'-'*20}  {'-'*18}")

    ptrs = []
    for size in sizes:
        ptr = libc.malloc(size)
        mechanism = "brk (heap)" if size < 128 * 1024 else "mmap (anon)"
        print(f"  {size:>12,}  {mechanism:>20}  0x{ptr:016x}")
        ptrs.append(ptr)

    # On Linux, we can check /proc/self/maps to verify
    if platform.system() == "Linux":
        print(f"\n  Checking /proc/self/maps for allocation regions...")
        try:
            with open("/proc/self/maps", "r") as f:
                maps = f.read()
            heap_lines = [l for l in maps.split("\n") if "[heap]" in l]
            anon_lines = [l for l in maps.split("\n")
                          if l.strip() and "rw-p" in l and "[" not in l
                          and "/" not in l]
            print(f"  Heap regions: {len(heap_lines)}")
            print(f"  Anonymous mmap regions: {len(anon_lines)}")
            for line in heap_lines[:3]:
                print(f"    {line}")
        except Exception as e:
            print(f"  Could not read maps: {e}")
    else:
        print(f"\n  /proc/self/maps not available on {platform.system()}.")
        print(f"  On macOS, use 'vmmap <pid>' to inspect memory regions.")

    # Free all allocations
    for ptr in ptrs:
        libc.free(ptr)

    print(f"\n  Key insight: The 128KB threshold (M_MMAP_THRESHOLD) determines")
    print(f"  whether malloc uses brk (fast, contiguous heap) or mmap (slower,")
    print(f"  individually freeable). Large allocations go straight to mmap.")
    print()


def demo_2_allocation_latency():
    """
    Demo 2: Measure Allocation Latency and Variance
    =================================================
    Time malloc/free for different sizes. Shows that small allocations
    from caches are fast but large ones (requiring syscalls) are slow.
    """
    print("=" * 70)
    print("DEMO 2: Allocation Latency by Size")
    print("=" * 70)

    libc_name = ctypes.util.find_library("c")
    if not libc_name:
        print("\n  Could not find libc. Using Python allocations instead.")
        # Fallback: use bytearray allocations
        sizes = [64, 1024, 64 * 1024, 256 * 1024, 1024 * 1024]
        iterations = 1000

        print(f"\n  Measuring bytearray allocation latency ({iterations} iterations):")
        print(f"\n  {'Size':>12}  {'Mean (ns)':>12}  {'P50 (ns)':>12}  {'P99 (ns)':>12}  {'Max (ns)':>12}")
        print(f"  {'-'*12}  {'-'*12}  {'-'*12}  {'-'*12}  {'-'*12}")

        for size in sizes:
            times = []
            for _ in range(iterations):
                t0 = time.perf_counter_ns()
                buf = bytearray(size)
                t1 = time.perf_counter_ns()
                times.append(t1 - t0)
                del buf

            times.sort()
            mean = sum(times) // len(times)
            p50 = times[len(times) // 2]
            p99 = times[int(len(times) * 0.99)]
            mx = times[-1]
            print(f"  {size:>12,}  {mean:>12,}  {p50:>12,}  {p99:>12,}  {mx:>12,}")
        print()
        return

    libc = ctypes.CDLL(libc_name, use_errno=True)
    libc.malloc.restype = ctypes.c_void_p
    libc.malloc.argtypes = [ctypes.c_size_t]
    libc.free.argtypes = [ctypes.c_void_p]

    sizes = [16, 64, 256, 1024, 4096, 64 * 1024, 128 * 1024,
             256 * 1024, 1024 * 1024]
    iterations = 2000

    # Warm up the allocator
    for _ in range(500):
        p = libc.malloc(1024)
        libc.free(p)

    print(f"\n  Measuring malloc/free latency ({iterations} iterations each):")
    print(f"\n  {'Size':>12}  {'Alloc mean':>12}  {'Alloc P99':>12}  {'Free mean':>12}  {'Alloc max':>12}")
    print(f"  {'-'*12}  {'-'*12}  {'-'*12}  {'-'*12}  {'-'*12}")

    for size in sizes:
        alloc_times = []
        free_times = []

        for _ in range(iterations):
            t0 = time.perf_counter_ns()
            ptr = libc.malloc(size)
            t1 = time.perf_counter_ns()
            t2 = time.perf_counter_ns()
            libc.free(ptr)
            t3 = time.perf_counter_ns()

            alloc_times.append(t1 - t0)
            free_times.append(t3 - t2)

        alloc_times.sort()
        free_times.sort()

        a_mean = sum(alloc_times) // len(alloc_times)
        a_p99 = alloc_times[int(len(alloc_times) * 0.99)]
        a_max = alloc_times[-1]
        f_mean = sum(free_times) // len(free_times)

        print(f"  {size:>12,}  {a_mean:>10,} ns  {a_p99:>10,} ns  {f_mean:>10,} ns  {a_max:>10,} ns")

    print(f"\n  Key observations:")
    print(f"  - Small allocations (fastbin/tcache): very fast, low variance")
    print(f"  - Crossing 128KB threshold: latency jumps (mmap syscall)")
    print(f"  - P99/max shows tail latency -- the enemy of HFT")
    print(f"  - Even a SINGLE slow malloc can blow a latency budget")
    print()


def demo_3_free_list_allocator():
    """
    Demo 3: Simple Free-List Allocator Implementation
    ===================================================
    Build a basic allocator from scratch to understand the core concept.
    Manages a fixed pool of memory with a linked free list.
    """
    print("=" * 70)
    print("DEMO 3: Free-List Allocator Implementation")
    print("=" * 70)

    class FreeListAllocator:
        """
        A simple free-list allocator over a fixed memory pool.

        Layout of each block:
        ┌──────────┬───────────┬──────────────────────┐
        │ size (4B)│ free (1B) │ user data (size - 5B) │
        └──────────┴───────────┴──────────────────────┘

        The free list is implicit: we scan blocks to find free ones.
        A production allocator would use explicit linked lists of
        free blocks organized by size class (bins).
        """

        HEADER_SIZE = 5  # 4 bytes size + 1 byte free flag

        def __init__(self, pool_size):
            self.pool = bytearray(pool_size)
            self.pool_size = pool_size
            self.alloc_count = 0
            self.free_count = 0

            # Initialize: one big free block spanning the entire pool
            struct.pack_into("<IB", self.pool, 0, pool_size, 1)  # size, free=1

        def _read_header(self, offset):
            """Read block header: (size, is_free)"""
            size, free = struct.unpack_from("<IB", self.pool, offset)
            return size, bool(free)

        def _write_header(self, offset, size, is_free):
            """Write block header."""
            struct.pack_into("<IB", self.pool, offset, size, 1 if is_free else 0)

        def malloc(self, requested_size):
            """
            First-fit allocation: scan free list, find first block >= requested.
            If block is much larger, split it.
            """
            needed = requested_size + self.HEADER_SIZE
            min_block = self.HEADER_SIZE + 1  # minimum block: header + 1 byte

            offset = 0
            while offset < self.pool_size:
                size, is_free = self._read_header(offset)
                if size == 0:
                    break

                if is_free and size >= needed:
                    # Found a suitable free block
                    remaining = size - needed
                    if remaining >= min_block:
                        # Split: create a new free block from the remainder
                        self._write_header(offset, needed, False)
                        self._write_header(offset + needed, remaining, True)
                    else:
                        # Use the entire block (avoid tiny fragments)
                        self._write_header(offset, size, False)

                    self.alloc_count += 1
                    return offset + self.HEADER_SIZE  # return pointer to user data

                offset += size

            return None  # out of memory

        def free(self, ptr):
            """Free a block and coalesce with adjacent free blocks."""
            if ptr is None:
                return

            block_offset = ptr - self.HEADER_SIZE
            size, is_free = self._read_header(block_offset)

            if is_free:
                return  # double-free protection

            self._write_header(block_offset, size, True)
            self.free_count += 1

            # Coalesce with next block if it's free
            next_offset = block_offset + size
            if next_offset < self.pool_size:
                next_size, next_free = self._read_header(next_offset)
                if next_free and next_size > 0:
                    merged_size = size + next_size
                    self._write_header(block_offset, merged_size, True)

        def write(self, ptr, data_byte, length):
            """Write a byte pattern to allocated memory."""
            for i in range(length):
                if ptr + i < self.pool_size:
                    self.pool[ptr + i] = data_byte

        def read(self, ptr, length):
            """Read bytes from allocated memory."""
            return bytes(self.pool[ptr:ptr + length])

        def stats(self):
            """Walk the heap and report fragmentation stats."""
            offset = 0
            free_blocks = 0
            used_blocks = 0
            free_bytes = 0
            used_bytes = 0
            largest_free = 0

            while offset < self.pool_size:
                size, is_free = self._read_header(offset)
                if size == 0:
                    break
                if is_free:
                    free_blocks += 1
                    free_bytes += size - self.HEADER_SIZE
                    largest_free = max(largest_free, size - self.HEADER_SIZE)
                else:
                    used_blocks += 1
                    used_bytes += size - self.HEADER_SIZE
                offset += size

            return {
                "free_blocks": free_blocks,
                "used_blocks": used_blocks,
                "free_bytes": free_bytes,
                "used_bytes": used_bytes,
                "largest_free": largest_free,
                "fragmentation": 1.0 - (largest_free / max(free_bytes, 1))
                                 if free_bytes > 0 else 0.0,
            }

    # Exercise the allocator
    alloc = FreeListAllocator(4096)

    print(f"\n  Pool size: 4096 bytes")
    print(f"\n  Allocation sequence:")

    ptrs = []
    for size in [100, 200, 300, 150, 250]:
        ptr = alloc.malloc(size)
        if ptr is not None:
            alloc.write(ptr, 0xAA, size)
            ptrs.append((ptr, size))
            print(f"    malloc({size:>4}) -> offset {ptr:>5}")
        else:
            print(f"    malloc({size:>4}) -> FAILED (out of memory)")

    stats = alloc.stats()
    print(f"\n  After allocations:")
    print(f"    Used blocks: {stats['used_blocks']}, Used bytes: {stats['used_bytes']}")
    print(f"    Free blocks: {stats['free_blocks']}, Free bytes: {stats['free_bytes']}")

    # Free alternating blocks to create fragmentation
    print(f"\n  Freeing alternating blocks (indices 0, 2, 4)...")
    for i in [0, 2, 4]:
        if i < len(ptrs):
            alloc.free(ptrs[i][0])
            print(f"    free(offset {ptrs[i][0]}) -- was {ptrs[i][1]} bytes")

    stats = alloc.stats()
    print(f"\n  After fragmented frees:")
    print(f"    Used blocks: {stats['used_blocks']}, Used bytes: {stats['used_bytes']}")
    print(f"    Free blocks: {stats['free_blocks']}, Free bytes: {stats['free_bytes']}")
    print(f"    Largest free block: {stats['largest_free']} bytes")
    print(f"    Fragmentation index: {stats['fragmentation']:.2%}")

    # Try to allocate a block larger than any free block
    big_alloc = stats["largest_free"] + 100
    ptr = alloc.malloc(big_alloc)
    print(f"\n  malloc({big_alloc}) -> {'FAILED (fragmentation!)' if ptr is None else f'offset {ptr}'}")
    print(f"  Total free: {stats['free_bytes']} bytes, but largest contiguous: {stats['largest_free']}")
    print(f"  This is external fragmentation -- free memory exists but isn't contiguous.")
    print()


def demo_4_buddy_allocator():
    """
    Demo 4: Buddy System Allocator Simulation
    ===========================================
    Simulates the kernel's buddy allocator for physical page management.
    Manages blocks in powers of 2.
    """
    print("=" * 70)
    print("DEMO 4: Buddy System Allocator Simulation")
    print("=" * 70)

    class BuddyAllocator:
        """
        Simulates a buddy system allocator.

        Total memory = 2^max_order pages.
        Each block is 2^order pages.
        Free lists are maintained per order.

        Example with max_order=4 (16 pages):
          Order 4: [0-15]  (one block of 16 pages)
          Order 3: []      (empty)
          Order 2: []      (empty)
          Order 1: []      (empty)
          Order 0: []      (empty)
        """

        def __init__(self, max_order):
            self.max_order = max_order
            self.total_pages = 1 << max_order

            # free_lists[order] = set of starting page indices
            self.free_lists = [set() for _ in range(max_order + 1)]
            self.free_lists[max_order].add(0)

            # Track allocated blocks: start_page -> order
            self.allocated = {}
            self.split_count = 0
            self.merge_count = 0

        def _buddy_of(self, page, order):
            """Find the buddy's starting page. XOR with block size."""
            return page ^ (1 << order)

        def allocate(self, order):
            """Allocate a block of 2^order pages."""
            # Find the smallest available block >= requested order
            for o in range(order, self.max_order + 1):
                if self.free_lists[o]:
                    block = min(self.free_lists[o])  # take lowest address
                    self.free_lists[o].remove(block)

                    # Split down to the requested order
                    while o > order:
                        o -= 1
                        self.split_count += 1
                        buddy = block + (1 << o)
                        self.free_lists[o].add(buddy)

                    self.allocated[block] = order
                    return block

            return None  # out of memory

        def free(self, page):
            """Free a block and coalesce with buddy if possible."""
            if page not in self.allocated:
                return False

            order = self.allocated.pop(page)

            # Try to merge with buddy, recursively
            while order < self.max_order:
                buddy = self._buddy_of(page, order)
                if buddy in self.free_lists[order]:
                    # Buddy is free -- merge
                    self.free_lists[order].remove(buddy)
                    self.merge_count += 1
                    page = min(page, buddy)  # merged block starts at lower address
                    order += 1
                else:
                    break

            self.free_lists[order].add(page)
            return True

        def display(self):
            """Show the current state of free lists."""
            for o in range(self.max_order + 1):
                blocks = sorted(self.free_lists[o])
                block_str = ", ".join(f"[{b}-{b + (1 << o) - 1}]" for b in blocks)
                if not block_str:
                    block_str = "(empty)"
                print(f"    Order {o} ({1 << o:>4} pages): {block_str}")

    MAX_ORDER = 5  # 32 pages total
    buddy = BuddyAllocator(MAX_ORDER)

    print(f"\n  Buddy allocator: {buddy.total_pages} pages, max order {MAX_ORDER}")
    print(f"\n  Initial state:")
    buddy.display()

    # Allocate some blocks
    allocations = []
    requests = [
        (0, "1 page"),
        (0, "1 page"),
        (2, "4 pages"),
        (1, "2 pages"),
        (3, "8 pages"),
    ]

    print(f"\n  Allocation sequence:")
    for order, desc in requests:
        page = buddy.allocate(order)
        if page is not None:
            allocations.append((page, order, desc))
            print(f"    allocate(order={order}, {desc:>8}) -> page {page:>3}"
                  f"  [{page}-{page + (1 << order) - 1}]")
        else:
            print(f"    allocate(order={order}, {desc:>8}) -> FAILED")

    print(f"\n  After allocations (splits: {buddy.split_count}):")
    buddy.display()

    # Free some blocks to demonstrate coalescing
    print(f"\n  Freeing blocks:")
    for page, order, desc in allocations[:2]:
        buddy.free(page)
        print(f"    free(page={page}, {desc}) -- merges: {buddy.merge_count}")

    print(f"\n  After frees (merges: {buddy.merge_count}):")
    buddy.display()

    # Free remaining to show full coalescing
    print(f"\n  Freeing all remaining blocks:")
    for page, order, desc in allocations[2:]:
        buddy.free(page)
    print(f"  Total merges: {buddy.merge_count}")

    print(f"\n  Final state (should be single order-{MAX_ORDER} block):")
    buddy.display()

    print(f"\n  Key insight: The buddy system prevents external fragmentation")
    print(f"  by always splitting/merging power-of-2 aligned blocks.")
    print(f"  This guarantees that if enough total memory is free, large")
    print(f"  allocations will succeed (unlike arbitrary free-list allocators).")
    print()


def demo_5_fragmentation_comparison():
    """
    Demo 5: Fragmentation -- Sequential vs Random Free Patterns
    =============================================================
    Show how different free patterns create different fragmentation levels.
    Demonstrates why allocation pattern matters for long-running systems.
    """
    print("=" * 70)
    print("DEMO 5: Fragmentation from Different Free Patterns")
    print("=" * 70)

    class SimplePoolAllocator:
        """Fixed-size block allocator -- ZERO fragmentation by design."""

        def __init__(self, block_size, num_blocks):
            self.block_size = block_size
            self.num_blocks = num_blocks
            self.pool = bytearray(block_size * num_blocks)
            self.free_stack = list(range(num_blocks))  # stack of free indices
            self.allocated = set()

        def alloc(self):
            if not self.free_stack:
                return None
            idx = self.free_stack.pop()
            self.allocated.add(idx)
            return idx

        def free(self, idx):
            if idx in self.allocated:
                self.allocated.discard(idx)
                self.free_stack.append(idx)

    # Simulate variable-size allocation with fragmentation
    pool_size = 10000
    alloc_sizes = [16, 32, 64, 128, 256]
    num_allocs = 200

    print(f"\n  Simulating {num_allocs} variable-size allocations in a {pool_size}-byte pool")

    # Pattern 1: Sequential allocation, sequential free (LIFO)
    # Pattern 2: Sequential allocation, random free
    # Pattern 3: Sequential allocation, every-other free

    patterns = {
        "LIFO (stack-like)": lambda ptrs: list(reversed(ptrs)),
        "Random order":      lambda ptrs: random.sample(ptrs, len(ptrs)),
        "Every other":       lambda ptrs: [p for i, p in enumerate(ptrs) if i % 2 == 0],
    }

    for pattern_name, free_order_fn in patterns.items():
        # Simple heap simulation
        heap = [True] * pool_size  # True = free
        allocations = []

        # Allocate
        for _ in range(num_allocs):
            size = random.choice(alloc_sizes)
            # First-fit search
            start = None
            for i in range(pool_size - size):
                if all(heap[i:i + size]):
                    start = i
                    break
            if start is not None:
                for i in range(start, start + size):
                    heap[i] = False
                allocations.append((start, size))

        # Free according to pattern
        to_free = free_order_fn(allocations)
        half = len(to_free) // 2
        for start, size in to_free[:half]:
            for i in range(start, start + size):
                if i < pool_size:
                    heap[i] = True

        # Measure fragmentation
        free_bytes = sum(1 for x in heap if x)
        largest_free = 0
        current_run = 0
        free_regions = 0
        for x in heap:
            if x:
                current_run += 1
            else:
                if current_run > 0:
                    largest_free = max(largest_free, current_run)
                    free_regions += 1
                current_run = 0
        if current_run > 0:
            largest_free = max(largest_free, current_run)
            free_regions += 1

        frag = 1.0 - (largest_free / max(free_bytes, 1)) if free_bytes > 0 else 0
        print(f"\n  Pattern: {pattern_name}")
        print(f"    Allocated: {len(allocations)}, Freed: {half}")
        print(f"    Free bytes: {free_bytes}, Free regions: {free_regions}")
        print(f"    Largest free block: {largest_free}")
        print(f"    Fragmentation: {frag:.2%}")

    # Show fixed-size pool as the solution
    print(f"\n  Fixed-size pool allocator (HFT solution):")
    pool = SimplePoolAllocator(block_size=64, num_blocks=200)

    allocs = []
    for _ in range(150):
        idx = pool.alloc()
        if idx is not None:
            allocs.append(idx)

    # Free random half
    random.shuffle(allocs)
    for idx in allocs[:75]:
        pool.free(idx)

    print(f"    Allocated: 150, Freed: 75")
    print(f"    Free slots: {len(pool.free_stack)}")
    print(f"    Fragmentation: 0.00% (impossible with fixed-size blocks)")
    print(f"    Alloc latency: O(1) always (just pop from free stack)")

    print(f"\n  Key insight: Variable-size allocation + random frees = fragmentation.")
    print(f"  HFT systems use fixed-size pools to guarantee O(1) alloc with ZERO")
    print(f"  fragmentation. Different pool per object size (like a slab allocator).")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
#
# 1. malloc() is NOT a syscall -- it's a C library function that manages
#    a user-space heap on top of brk() and mmap() syscalls.
#
# 2. Small allocations use brk() (contiguous heap extension).
#    Large allocations (>= 128KB) use mmap() (individually freeable).
#
# 3. ALLOCATOR FAST PATH: thread-local cache -> bins -> heap extension.
#    Fast path is ~20-50 ns. Slow path (syscall) is 1000x+ more.
#
# 4. FRAGMENTATION is the #1 enemy of long-running allocators.
#    External fragmentation: free memory exists but is not contiguous.
#    Internal fragmentation: allocated blocks are larger than requested.
#
# 5. BUDDY SYSTEM (kernel): power-of-2 blocks with merge-on-free.
#    Prevents external fragmentation at the cost of internal waste.
#
# 6. SLAB ALLOCATOR (kernel): fixed-size object caches. O(1) alloc,
#    zero external fragmentation, constructor caching.
#
# 7. HFT RULE: Never call malloc on the hot path. Pre-allocate pools
#    of fixed-size blocks at startup. Use bump allocators or ring
#    buffers for sequential access patterns.
#
# 8. jemalloc/tcmalloc are better than ptmalloc2 for multithreaded
#    workloads. Both use thread-local caches and size classes.
# =============================================================================

if __name__ == "__main__":
    print("Day 21: Memory Allocation -- From malloc to Custom Allocators")
    print(f"Platform: {platform.system()} {platform.machine()}")
    print(f"Page size: {PAGE_SIZE} bytes")
    print()

    random.seed(42)  # reproducible fragmentation demos

    demo_1_brk_vs_mmap_detection()
    demo_2_allocation_latency()
    demo_3_free_list_allocator()
    demo_4_buddy_allocator()
    demo_5_fragmentation_comparison()

    print("=" * 70)
    print("All demos complete. Review allocator behavior and fragmentation patterns.")
    print("=" * 70)

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, "Free-Space Management" -- free lists, splitting/coalescing,
#   fragmentation, and the policies behind malloc.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-freespace.pdf
# - Jason Evans, "A Scalable Concurrent malloc(3) Implementation for
#   FreeBSD" (2006, BSDCan) -- jemalloc: arenas, thread caches,
#   fragmentation.
#   https://people.freebsd.org/~jasone/jemalloc/bsdcan2006/jemalloc.pdf
# - glibc "Malloc Internals" -- ptmalloc2 arenas, bins, fastbins, tcache.
#   https://sourceware.org/glibc/wiki/MallocInternals
# =============================================================================
