"""
Exercise -- Day 56: Memory Pools, mmap, Allocation Strategies
==============================================================

Instructions:
    1. Answer the quiz (multiple choice) by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_63.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why is calling malloc() for every small object expensive?
    A) malloc is implemented in pure Python
    B) Each call requires a system call that traps into the kernel
    C) It must search free lists, may call sbrk/mmap, and causes
       fragmentation and cache misses
    D) malloc only works for objects larger than 4 KB

Q2: What is the key difference between a memory pool and an arena?
    A) There is no difference -- they are synonyms
    B) A pool hands out fixed-size blocks from pre-allocated memory;
       an arena allocates variable sizes via bump pointer and frees
       everything at once
    C) An arena is faster because it uses mmap
    D) A pool can only be used in single-threaded code

Q3: What is the main advantage of mmap over malloc for large buffers
    shared between processes?
    A) mmap is faster for small allocations
    B) mmap lets multiple processes map the same physical pages into
       their address spaces without copying
    C) mmap automatically locks memory against swapping
    D) mmap uses less virtual address space

Q4: CPython's pymalloc uses its own allocator for objects up to what size?
    A) 64 bytes
    B) 128 bytes
    C) 256 bytes
    D) 512 bytes

Q5: What does MAP_ANONYMOUS mean when calling mmap?
    A) The mapping is backed by a named file on disk
    B) The mapping is not backed by any file; memory is zero-initialized
       and private to the process (or shared if MAP_SHARED is also set)
    C) The mapping cannot be read by the current user
    D) The mapping is automatically encrypted

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = C  malloc searches free lists, may call sbrk/mmap, causes fragmentation.
Q2 = B  Pool = fixed-size blocks + free list; arena = bump pointer + bulk free.
Q3 = B  mmap shares physical pages across processes without data copying.
Q4 = D  pymalloc handles objects <= 512 bytes; larger ones go to system malloc.
Q5 = B  MAP_ANONYMOUS = no file backing; pages are zero-filled on demand.
"""

import time
import mmap
import os
import struct
import multiprocessing
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────



# =============================================================================
# EXERCISE 1: Implement a fixed-size memory pool with free list
# =============================================================================
def exercise_1_fixed_size_pool():
    """
    TODO:
    Implement a FixedPool class that pre-allocates a bytearray of
    (block_size * num_blocks) bytes.  Maintain a free list (list of
    available block indices).

    - alloc() -> returns (index, memoryview of that block), or raises
      if pool is exhausted.
    - free(index) -> returns the block to the free list.

    Allocate all blocks, free half of them, re-allocate those freed blocks.
    Print pool utilization at each stage.

    Return: dict {"block_size": int, "num_blocks": int,
                  "alloc_after_full": int, "after_free": int,
                  "after_realloc": int}
    """
    pass


# =============================================================================
# EXERCISE 2: Use mmap for shared memory between two processes
# =============================================================================
def exercise_2_mmap_shared_memory():
    """
    TODO:
    - Create an anonymous mmap region (or use mmap.mmap(-1, size)) that
      can be shared between a parent and child process (use
      multiprocessing with fork start method or os.fork).
    - The parent writes a struct (e.g., 3 integers) into the mmap region.
    - The child reads and verifies those values, then writes back a
      modified version.
    - The parent reads the child's modifications.

    Return: dict {"parent_wrote": tuple, "child_read": tuple,
                  "child_wrote": tuple, "parent_read_back": tuple}
    """
    pass


# =============================================================================
# EXERCISE 3: Compare pooled vs fresh allocation speeds
# =============================================================================
def exercise_3_pooled_vs_fresh_allocation():
    """
    TODO:
    - Benchmark allocating and freeing N=100,000 small objects (e.g.,
      bytearrays of 64 bytes) one at a time using normal Python
      allocation (bytearray(64) in a loop).
    - Then benchmark the same pattern using a pre-allocated pool:
      slice from a large pre-allocated bytearray, track free slots
      with a list.
    - Measure and compare the time for each approach.

    Return: dict {"fresh_alloc_ms": float, "pool_alloc_ms": float,
                  "speedup": float}
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1_fixed_size_pool():
    class FixedPool:
        def __init__(self, block_size, num_blocks):
            self.block_size = block_size
            self.num_blocks = num_blocks
            self.buffer = bytearray(block_size * num_blocks)
            self.view = memoryview(self.buffer)
            self.free_list = list(range(num_blocks))

        def alloc(self):
            if not self.free_list:
                raise MemoryError("Pool exhausted")
            idx = self.free_list.pop()
            start = idx * self.block_size
            return idx, self.view[start:start + self.block_size]

        def free(self, idx):
            if idx in self.free_list:
                raise ValueError(f"Block {idx} already free")
            self.free_list.append(idx)

        @property
        def used(self):
            return self.num_blocks - len(self.free_list)

    block_size = 256
    num_blocks = 16
    pool = FixedPool(block_size, num_blocks)

    # Allocate all blocks
    allocated = []
    for _ in range(num_blocks):
        idx, blk = pool.alloc()
        blk[:4] = b'\xDE\xAD\xBE\xEF'
        allocated.append(idx)

    alloc_after_full = pool.used
    print(f"[Solution 1] After full alloc: {alloc_after_full}/{num_blocks} used")

    # Free half
    for idx in allocated[:num_blocks // 2]:
        pool.free(idx)

    after_free = pool.used
    print(f"[Solution 1] After freeing half: {after_free}/{num_blocks} used")

    # Re-allocate freed blocks
    for _ in range(num_blocks // 2):
        idx, blk = pool.alloc()

    after_realloc = pool.used
    print(f"[Solution 1] After re-alloc: {after_realloc}/{num_blocks} used")
    print(f"  --> Pool recycles blocks without system allocator overhead.")

    return {
        "block_size": block_size,
        "num_blocks": num_blocks,
        "alloc_after_full": alloc_after_full,
        "after_free": after_free,
        "after_realloc": after_realloc,
    }


def solution_2_mmap_shared_memory():
    SIZE = 4096
    FMT = "3i"  # 3 integers
    FMT_SIZE = struct.calcsize(FMT)

    shared_mem = mmap.mmap(-1, SIZE)

    parent_values = (42, 99, 7)
    struct.pack_into(FMT, shared_mem, 0, *parent_values)

    def child_work(mm):
        child_read = struct.unpack_from(FMT, mm, 0)
        child_values = tuple(v * 10 for v in child_read)
        struct.pack_into(FMT, mm, FMT_SIZE, *child_values)
        return child_read, child_values

    # Use fork via os.fork for true shared mmap
    read_fd, write_fd = os.pipe()

    pid = os.fork()
    if pid == 0:
        # Child process
        os.close(read_fd)
        child_read = struct.unpack_from(FMT, shared_mem, 0)
        child_values = tuple(v * 10 for v in child_read)
        struct.pack_into(FMT, shared_mem, FMT_SIZE, *child_values)
        # Signal parent that child is done
        os.write(write_fd, b'\x01')
        os.close(write_fd)
        os._exit(0)
    else:
        # Parent process
        os.close(write_fd)
        os.read(read_fd, 1)  # Wait for child
        os.close(read_fd)
        os.waitpid(pid, 0)

        parent_read_back = struct.unpack_from(FMT, shared_mem, FMT_SIZE)
        child_read = parent_values  # child read what parent wrote
        child_wrote = tuple(v * 10 for v in parent_values)

        shared_mem.close()

        result = {
            "parent_wrote": parent_values,
            "child_read": child_read,
            "child_wrote": child_wrote,
            "parent_read_back": parent_read_back,
        }
        print(f"[Solution 2] Parent wrote:     {parent_values}")
        print(f"[Solution 2] Child read:       {child_read}")
        print(f"[Solution 2] Child wrote back: {child_wrote}")
        print(f"[Solution 2] Parent read back: {parent_read_back}")
        assert parent_read_back == child_wrote, "Shared mmap verification failed!"
        print(f"  --> mmap region was shared: child's writes visible to parent.")
        return result


def solution_3_pooled_vs_fresh_allocation():
    N = 100_000
    BLOCK = 64

    # Fresh allocation: create and discard N bytearrays
    start = time.perf_counter()
    for _ in range(N):
        obj = bytearray(BLOCK)
        obj[0] = 0xFF  # touch it
    fresh_ms = (time.perf_counter() - start) * 1000

    # Pooled allocation: pre-allocate, then slice
    pool_buf = bytearray(BLOCK * N)
    pool_view = memoryview(pool_buf)
    free_stack = list(range(N))

    start = time.perf_counter()
    held = []
    for _ in range(N):
        idx = free_stack.pop()
        blk = pool_view[idx * BLOCK:(idx + 1) * BLOCK]
        blk[0] = 0xFF  # touch it
        held.append(idx)
    # Free all back
    for idx in held:
        free_stack.append(idx)
    pool_ms = (time.perf_counter() - start) * 1000

    speedup = fresh_ms / pool_ms if pool_ms > 0 else float("inf")

    result = {
        "fresh_alloc_ms": round(fresh_ms, 2),
        "pool_alloc_ms": round(pool_ms, 2),
        "speedup": round(speedup, 2),
    }
    print(f"[Solution 3] Fresh allocation: {fresh_ms:.2f} ms")
    print(f"[Solution 3] Pool allocation:  {pool_ms:.2f} ms")
    print(f"[Solution 3] Speedup:          {speedup:.2f}x")
    print(f"  --> Pooled allocation avoids per-object malloc overhead.")
    return result


# ===================================================================
# Main
# ===================================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 63 Exercises -- Memory Pools, mmap, Allocation Strategies")
    print("=" * 60)

    print("\n--- Solution 1: Fixed-Size Memory Pool ---")
    solution_1_fixed_size_pool()

    print("\n--- Solution 2: mmap Shared Memory ---")
    solution_2_mmap_shared_memory()

    print("\n--- Solution 3: Pooled vs Fresh Allocation ---")
    solution_3_pooled_vs_fresh_allocation()

    print("\n" + "=" * 60)
    print("All solutions completed.")
    print("=" * 60)
