"""
Exercise Day 21: Memory Allocation

Topics: malloc internals, free-list allocators, buddy system, slab allocators,
memory pools, and why HFT systems avoid dynamic allocation on hot paths.

These exercises build allocator implementations from scratch to understand
the trade-offs that drive real-world memory allocation strategies.
"""

import time
import struct
import ctypes
import sys
import os
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# ============================================================
# QUIZ QUESTIONS (answers at bottom)
# ============================================================

# Q1: In glibc's malloc implementation, at what allocation size threshold
#     does it switch from using brk/sbrk to using mmap?
# a) 64 KB
# b) 128 KB (MMAP_THRESHOLD default)
# c) 256 KB
# d) 1 MB

# Q2: Why do per-thread arenas in modern allocators (e.g., glibc ptmalloc2)
#     reduce contention compared to a single global heap?
# a) They use lock-free algorithms exclusively
# b) Each thread gets its own arena, so threads rarely compete for the same lock
# c) They disable locking entirely for safety
# d) They allocate from the stack instead of the heap

# Q3: In a buddy system allocator starting with a 256-byte block, if you
#     request 50 bytes, what sizes result from successive splits?
# a) 256 -> 128 -> 64 (allocate 64-byte block)
# b) 256 -> 200 -> 100 -> 50 (allocate 50-byte block)
# c) 256 -> 128 (allocate 128-byte block)
# d) 256 -> 64 -> 32 (allocate 32-byte block)

# Q4: What is the difference between external and internal fragmentation?
# a) External = wasted space inside allocated blocks; Internal = gaps between blocks
# b) External = unusable gaps between allocated blocks; Internal = wasted space
#    inside an allocated block (padding/alignment)
# c) External = fragmentation on disk; Internal = fragmentation in RAM
# d) They are the same thing with different names

# Q5: Why do HFT firms avoid calling malloc/free on hot (latency-critical) paths?
# a) malloc is not thread-safe
# b) malloc can trigger unpredictable latency from brk/mmap syscalls,
#    lock contention, and fragmentation-induced searches
# c) malloc always uses mmap which is slow
# d) malloc does not work with NUMA architectures


# ============================================================
# CODING EXERCISES
# ============================================================

# Exercise 1: Free-List Allocator with Multiple Fit Policies
# ----------------------------------------------------------
# Implement a free-list memory allocator that manages a contiguous byte buffer.
# Support three allocation policies:
#   - first_fit: use the first free block that is large enough
#   - best_fit:  use the smallest free block that is large enough
#   - worst_fit: use the largest free block
# Track free blocks as a list of (offset, size) tuples.
# Support alloc(size) -> offset and free(offset) -> None with coalescing.

def exercise_1():
    """Implement FreeListAllocator with first_fit, best_fit, worst_fit."""
    pass


# Exercise 2: Buddy System Allocator
# -----------------------------------
# Implement a buddy system allocator for a buffer of size 2^N bytes.
# - Only allocate power-of-2 sized blocks.
# - Round up requests to the next power of 2.
# - Track free lists per order (log2 of block size).
# - On alloc: find the smallest sufficient free block, split as needed.
# - On free: merge (coalesce) with the buddy if the buddy is also free.

def exercise_2():
    """Implement BuddyAllocator with alloc/free and buddy coalescing."""
    pass


# Exercise 3: Allocation Latency Measurement
# -------------------------------------------
# Measure the latency of Python object allocation at different sizes:
#   - Small: bytearray(16)
#   - Medium: bytearray(1024)
#   - Large: bytearray(256 * 1024)
# For each size, perform 10,000 allocations, measure per-allocation time,
# and report min, mean, max, and p99 latency in microseconds.

def exercise_3():
    """Measure allocation latency for small, medium, and large objects."""
    pass


# Exercise 4: Slab Allocator
# ---------------------------
# Implement a slab allocator for fixed-size objects.
# - A Slab holds N objects of fixed size in a contiguous buffer.
# - Track free slots with a freelist (stack of indices).
# - SlabAllocator manages multiple Slabs: when one is full, allocate a new Slab.
# - alloc() returns (slab_id, slot_index), free(slab_id, slot_index) returns slot.

def exercise_4():
    """Implement SlabAllocator with Slab management."""
    pass


# Exercise 5: Pre-allocated Memory Pool
# ---------------------------------------
# Build a MemoryPool that pre-allocates N fixed-size blocks at init time.
# - alloc() returns a block in O(1) using a free stack.
# - free(block) returns the block to the pool in O(1).
# - Demonstrate zero allocation on the hot path by timing alloc/free cycles
#   and comparing with direct bytearray allocation.

def exercise_5():
    """Implement MemoryPool with O(1) alloc/free."""
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

# Quiz Answers:
# Q1: b) 128 KB. glibc's default MMAP_THRESHOLD is 128 KB (131072 bytes).
#     Allocations >= this threshold use mmap(); smaller ones use brk/sbrk
#     to extend the heap. The threshold can be tuned with mallopt().
#
# Q2: b) Each thread gets its own arena, so threads rarely compete for the
#     same lock. ptmalloc2 creates up to 8*ncores arenas. Threads are
#     assigned arenas, reducing lock contention vs. a single global lock.
#
# Q3: a) 256 -> 128 -> 64. The buddy system splits in half at each level.
#     A 50-byte request rounds up to 64 (next power of 2). We split 256
#     into two 128s, then split one 128 into two 64s, and allocate one 64.
#
# Q4: b) External fragmentation = unusable gaps between allocated blocks
#     (total free memory is sufficient but no single contiguous block is
#     large enough). Internal fragmentation = wasted space within an
#     allocated block due to rounding, alignment, or minimum block sizes.
#
# Q5: b) malloc can trigger unpredictable latency from brk/mmap syscalls,
#     lock contention, and fragmentation-induced searches. In HFT, even a
#     single microsecond of jitter can miss a trade. Pre-allocated pools
#     and arena allocators provide deterministic O(1) allocation.


# --- Exercise 1 Solution ---

class FreeListAllocator:
    """Manages a contiguous buffer with first-fit, best-fit, worst-fit policies."""

    def __init__(self, size, policy="first_fit"):
        self.size = size
        self.buffer = bytearray(size)
        self.free_blocks = [(0, size)]  # list of (offset, size)
        self.allocated = {}  # offset -> size
        if policy not in ("first_fit", "best_fit", "worst_fit"):
            raise ValueError(f"Unknown policy: {policy}")
        self.policy = policy

    def alloc(self, req_size):
        """Allocate req_size bytes. Returns offset or None if no fit."""
        if req_size <= 0:
            return None
        candidates = [(i, off, sz) for i, (off, sz) in enumerate(self.free_blocks)
                       if sz >= req_size]
        if not candidates:
            return None

        if self.policy == "first_fit":
            idx, offset, block_size = candidates[0]
        elif self.policy == "best_fit":
            idx, offset, block_size = min(candidates, key=lambda x: x[2])
        elif self.policy == "worst_fit":
            idx, offset, block_size = max(candidates, key=lambda x: x[2])

        # Remove the chosen free block
        self.free_blocks.pop(idx)
        # If there is leftover space, create a new free block
        leftover = block_size - req_size
        if leftover > 0:
            self.free_blocks.append((offset + req_size, leftover))
            self.free_blocks.sort()
        self.allocated[offset] = req_size
        return offset

    def free(self, offset):
        """Free the block at offset. Coalesce with adjacent free blocks."""
        if offset not in self.allocated:
            raise ValueError(f"No allocation at offset {offset}")
        size = self.allocated.pop(offset)
        self.free_blocks.append((offset, size))
        self.free_blocks.sort()
        self._coalesce()

    def _coalesce(self):
        """Merge adjacent free blocks."""
        if len(self.free_blocks) <= 1:
            return
        merged = [self.free_blocks[0]]
        for off, sz in self.free_blocks[1:]:
            prev_off, prev_sz = merged[-1]
            if prev_off + prev_sz == off:
                merged[-1] = (prev_off, prev_sz + sz)
            else:
                merged.append((off, sz))
        self.free_blocks = merged

    def stats(self):
        total_free = sum(sz for _, sz in self.free_blocks)
        return {
            "total": self.size,
            "allocated": self.size - total_free,
            "free": total_free,
            "free_blocks": len(self.free_blocks),
            "allocated_blocks": len(self.allocated),
        }


def solution_1():
    """Demonstrate FreeListAllocator with all three policies."""
    for policy in ("first_fit", "best_fit", "worst_fit"):
        print(f"\n--- {policy.upper()} ---")
        alloc = FreeListAllocator(1024, policy=policy)

        offsets = []
        for size in [100, 200, 50, 300, 150]:
            off = alloc.alloc(size)
            offsets.append(off)
            print(f"  alloc({size:3d}) -> offset {off}")

        # Free some blocks to create gaps
        alloc.free(offsets[1])  # free 200-byte block
        alloc.free(offsets[3])  # free 300-byte block
        print(f"  Freed offsets {offsets[1]} and {offsets[3]}")
        print(f"  Free blocks: {alloc.free_blocks}")

        # Allocate into the gaps -- policy determines which gap is chosen
        off = alloc.alloc(180)
        print(f"  alloc(180) -> offset {off}")
        print(f"  Stats: {alloc.stats()}")


# --- Exercise 2 Solution ---

class BuddyAllocator:
    """Power-of-2 buddy system allocator."""

    def __init__(self, total_order):
        """total_order: allocator manages 2^total_order bytes."""
        self.total_order = total_order
        self.total_size = 1 << total_order
        # free_lists[order] = set of block start offsets at that order
        self.free_lists = {order: set() for order in range(total_order + 1)}
        self.free_lists[total_order].add(0)
        self.allocated = {}  # offset -> order

    @staticmethod
    def _next_power_of_2_order(n):
        """Return the smallest order k such that 2^k >= n."""
        if n <= 0:
            return 0
        order = 0
        while (1 << order) < n:
            order += 1
        return order

    def alloc(self, size):
        """Allocate at least 'size' bytes. Returns offset or None."""
        needed_order = self._next_power_of_2_order(size)
        if needed_order > self.total_order:
            return None

        # Find smallest order with a free block
        for order in range(needed_order, self.total_order + 1):
            if self.free_lists[order]:
                break
        else:
            return None

        # Split down to needed_order
        block = min(self.free_lists[order])
        self.free_lists[order].remove(block)
        while order > needed_order:
            order -= 1
            buddy = block + (1 << order)
            self.free_lists[order].add(buddy)

        self.allocated[block] = needed_order
        return block

    def free(self, offset):
        """Free block at offset and coalesce with buddy if possible."""
        if offset not in self.allocated:
            raise ValueError(f"No allocation at offset {offset}")
        order = self.allocated.pop(offset)

        # Try to merge with buddy
        while order < self.total_order:
            buddy = offset ^ (1 << order)
            if buddy in self.free_lists[order]:
                self.free_lists[order].remove(buddy)
                offset = min(offset, buddy)
                order += 1
            else:
                break
        self.free_lists[order].add(offset)

    def stats(self):
        free_bytes = sum((1 << order) * len(blocks)
                         for order, blocks in self.free_lists.items())
        return {
            "total": self.total_size,
            "allocated": self.total_size - free_bytes,
            "free": free_bytes,
            "allocations": len(self.allocated),
            "free_lists": {order: len(blocks) for order, blocks in
                           self.free_lists.items() if blocks},
        }


def solution_2():
    """Demonstrate BuddyAllocator with splits and coalescing."""
    alloc = BuddyAllocator(total_order=10)  # 1024 bytes
    print("Buddy Allocator (1024 bytes total)")

    offsets = []
    for size in [50, 120, 200, 30]:
        off = alloc.alloc(size)
        actual = 1 << alloc.allocated[off]
        offsets.append(off)
        print(f"  alloc({size:3d}) -> offset {off:4d}, actual block {actual} bytes")

    print(f"  Stats: {alloc.stats()}")

    # Free in reverse to trigger coalescing
    for off in reversed(offsets):
        order = alloc.allocated.get(off)
        alloc.free(off)
        print(f"  free(offset={off}), coalesced upward")
    print(f"  After freeing all: {alloc.stats()}")


# --- Exercise 3 Solution ---

def solution_3():
    """Measure allocation latency at different sizes."""
    sizes = {"small (16B)": 16, "medium (1KB)": 1024, "large (256KB)": 256 * 1024}
    iterations = 10_000

    for label, size in sizes.items():
        latencies = []
        for _ in range(iterations):
            start = time.perf_counter_ns()
            buf = bytearray(size)
            end = time.perf_counter_ns()
            latencies.append((end - start) / 1000.0)  # nanoseconds to microseconds
            del buf

        latencies.sort()
        mean_us = sum(latencies) / len(latencies)
        p99_idx = int(0.99 * len(latencies))
        print(f"  {label:20s}: min={latencies[0]:.2f}us  mean={mean_us:.2f}us  "
              f"p99={latencies[p99_idx]:.2f}us  max={latencies[-1]:.2f}us")


# --- Exercise 4 Solution ---

class Slab:
    """A single slab holding N fixed-size objects."""

    def __init__(self, slab_id, obj_size, capacity):
        self.slab_id = slab_id
        self.obj_size = obj_size
        self.capacity = capacity
        self.buffer = bytearray(obj_size * capacity)
        # Free stack: indices of available slots (top = end of list)
        self.free_stack = list(range(capacity - 1, -1, -1))
        self.used_count = 0

    def is_full(self):
        return len(self.free_stack) == 0

    def is_empty(self):
        return self.used_count == 0

    def alloc(self):
        """Allocate a slot. Returns slot index or None."""
        if self.is_full():
            return None
        slot = self.free_stack.pop()
        self.used_count += 1
        return slot

    def free(self, slot):
        """Return a slot to the free stack."""
        if slot < 0 or slot >= self.capacity:
            raise ValueError(f"Invalid slot {slot}")
        self.free_stack.append(slot)
        self.used_count -= 1

    def write(self, slot, data):
        offset = slot * self.obj_size
        length = min(len(data), self.obj_size)
        self.buffer[offset:offset + length] = data[:length]

    def read(self, slot):
        offset = slot * self.obj_size
        return bytes(self.buffer[offset:offset + self.obj_size])


class SlabAllocator:
    """Manages multiple slabs for fixed-size object allocation."""

    def __init__(self, obj_size, slab_capacity=16):
        self.obj_size = obj_size
        self.slab_capacity = slab_capacity
        self.slabs = []
        self._add_slab()

    def _add_slab(self):
        slab = Slab(len(self.slabs), self.obj_size, self.slab_capacity)
        self.slabs.append(slab)
        return slab

    def alloc(self):
        """Allocate an object. Returns (slab_id, slot_index)."""
        # Find a slab with free space
        for slab in self.slabs:
            if not slab.is_full():
                slot = slab.alloc()
                return (slab.slab_id, slot)
        # All slabs full -- create a new one
        slab = self._add_slab()
        slot = slab.alloc()
        return (slab.slab_id, slot)

    def free(self, slab_id, slot):
        self.slabs[slab_id].free(slot)

    def stats(self):
        total_slots = sum(s.capacity for s in self.slabs)
        used_slots = sum(s.used_count for s in self.slabs)
        return {
            "slabs": len(self.slabs),
            "total_slots": total_slots,
            "used_slots": used_slots,
            "free_slots": total_slots - used_slots,
        }


def solution_4():
    """Demonstrate SlabAllocator."""
    print("Slab Allocator (obj_size=64, slab_capacity=4)")
    sa = SlabAllocator(obj_size=64, slab_capacity=4)

    handles = []
    for i in range(10):
        handle = sa.alloc()
        handles.append(handle)
        slab = sa.slabs[handle[0]]
        slab.write(handle[1], f"object-{i}".encode().ljust(64, b'\x00'))
        print(f"  alloc() -> slab={handle[0]}, slot={handle[1]}")

    print(f"  Stats: {sa.stats()}")

    # Read back
    h = handles[3]
    data = sa.slabs[h[0]].read(h[1])
    print(f"  Read slab={h[0]} slot={h[1]}: {data.rstrip(b'\\x00').decode()!r}")

    # Free some
    for h in handles[:5]:
        sa.free(h[0], h[1])
    print(f"  After freeing 5: {sa.stats()}")


# --- Exercise 5 Solution ---

class MemoryPool:
    """Pre-allocated memory pool with O(1) alloc/free."""

    def __init__(self, block_size, num_blocks):
        self.block_size = block_size
        self.num_blocks = num_blocks
        # Pre-allocate all blocks upfront
        self.blocks = [bytearray(block_size) for _ in range(num_blocks)]
        # Free stack for O(1) push/pop
        self.free_stack = list(range(num_blocks - 1, -1, -1))
        self.allocated_set = set()

    def alloc(self):
        """Return a pre-allocated block in O(1). Returns (index, buffer) or None."""
        if not self.free_stack:
            return None
        idx = self.free_stack.pop()
        self.allocated_set.add(idx)
        return idx, self.blocks[idx]

    def free(self, idx):
        """Return block to pool in O(1)."""
        if idx not in self.allocated_set:
            raise ValueError(f"Block {idx} is not allocated")
        self.allocated_set.remove(idx)
        # Clear the block (optional, for hygiene)
        self.blocks[idx][:] = b'\x00' * self.block_size
        self.free_stack.append(idx)

    def stats(self):
        return {
            "total": self.num_blocks,
            "allocated": len(self.allocated_set),
            "free": len(self.free_stack),
        }


def solution_5():
    """Demonstrate MemoryPool and compare latency with raw allocation."""
    block_size = 256
    num_blocks = 10_000
    iterations = num_blocks

    pool = MemoryPool(block_size, num_blocks)

    # --- Pool allocation timing ---
    pool_latencies = []
    handles = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        result = pool.alloc()
        end = time.perf_counter_ns()
        pool_latencies.append((end - start) / 1000.0)
        handles.append(result[0])

    # Free all back
    for h in handles:
        pool.free(h)

    # --- Raw bytearray allocation timing ---
    raw_latencies = []
    for _ in range(iterations):
        start = time.perf_counter_ns()
        buf = bytearray(block_size)
        end = time.perf_counter_ns()
        raw_latencies.append((end - start) / 1000.0)
        del buf

    pool_latencies.sort()
    raw_latencies.sort()

    def summarize(lat):
        p99 = lat[int(0.99 * len(lat))]
        return f"min={lat[0]:.2f}us  mean={sum(lat)/len(lat):.2f}us  p99={p99:.2f}us  max={lat[-1]:.2f}us"

    print(f"  Pool alloc ({block_size}B x {iterations}): {summarize(pool_latencies)}")
    print(f"  Raw  alloc ({block_size}B x {iterations}): {summarize(raw_latencies)}")
    print(f"  Pool provides deterministic O(1) alloc with no syscall risk.")


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print("=" * 60)
    print("Day 21: Memory Allocation")
    print("=" * 60)

    print("\n--- Exercise 1: Free-List Allocator ---")
    solution_1()

    print("\n--- Exercise 2: Buddy System Allocator ---")
    solution_2()

    print("\n--- Exercise 3: Allocation Latency ---")
    solution_3()

    print("\n--- Exercise 4: Slab Allocator ---")
    solution_4()

    print("\n--- Exercise 5: Memory Pool ---")
    solution_5()
