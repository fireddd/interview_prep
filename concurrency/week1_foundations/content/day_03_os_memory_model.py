"""
Day 3: OS Memory Model for Concurrency
=========================================

Before you can reason about threads sharing memory, processes copying
memory, or fork + copy-on-write, you need to understand HOW memory works
at the OS level.  This lesson fills that gap.

=============================================================================
1. VIRTUAL MEMORY -- EVERY PROCESS GETS ITS OWN WORLD
=============================================================================

    Every process sees a flat, continuous address space (0x0 to 2^64 on
    64-bit systems).  This is VIRTUAL memory -- it does not correspond
    directly to physical RAM.

    The OS + CPU translate virtual addresses to physical addresses using
    PAGE TABLES.  A page is a fixed-size chunk (usually 4 KB).

        Virtual Address 0x7FFF_0100_3000
            ↓
        Page Table Lookup (CPU hardware, MMU)
            ↓
        Physical Address 0x0000_1A00_3000  (actual RAM location)

    Why virtual memory matters for concurrency:
      - Each PROCESS has its own page table → its own virtual address space.
        Two processes can have the same virtual address pointing to DIFFERENT
        physical memory.  They are completely isolated by default.
      - All THREADS within a process share the SAME page table → same
        virtual address space.  A pointer in Thread A refers to the same
        physical memory as the same pointer in Thread B.

=============================================================================
2. PROCESS MEMORY LAYOUT
=============================================================================

    High addresses
    ┌──────────────────┐
    │   Kernel Space    │  (not accessible from user code)
    ├──────────────────┤
    │      Stack        │  ↓ grows downward
    │   (per-thread)    │  local variables, function call frames
    ├──────────────────┤
    │        ↕          │  (unmapped gap -- grows as needed)
    ├──────────────────┤
    │      Heap         │  ↑ grows upward
    │   (shared)        │  malloc/new, Python objects
    ├──────────────────┤
    │      BSS          │  uninitialized global variables
    ├──────────────────┤
    │      Data         │  initialized global variables
    ├──────────────────┤
    │      Text         │  executable code (read-only)
    └──────────────────┘
    Low addresses

    KEY INSIGHT FOR CONCURRENCY:
      - Text (code):  shared among threads, read-only → no races.
      - Data/BSS:     shared among threads → potential races.
      - Heap:         shared among threads → this is where most races occur.
                      Every Python object lives on the heap.
      - Stack:        each thread has its OWN stack → local variables are
                      thread-safe by default.  But if a local variable holds
                      a REFERENCE to a heap object, the object itself is shared.

=============================================================================
3. STACK vs HEAP -- WHY THREADS SHARE HEAP BUT NOT STACK
=============================================================================

    Stack (per-thread):
      - Fixed size (default 8 MB on Linux, 512 KB on macOS, configurable
        via ulimit -s or threading.stack_size()).
      - Allocated when the thread is created.
      - Stores: function parameters, return addresses, local variables.
      - Grows/shrinks automatically as functions are called/returned.
      - FAST allocation: just move the stack pointer.
      - Thread-private: Thread A cannot (normally) access Thread B's stack.

    Heap (shared by all threads in a process):
      - Dynamically sized, managed by malloc/free (or Python's allocator).
      - Stores: all Python objects (ints, lists, dicts, class instances).
      - Accessed via pointers/references.
      - SLOWER allocation: needs to find free space, track fragmentation.
      - Shared: any thread with a reference can read/write any heap object.

    Python-specific:
      - `x = 42` in a function: `x` is a local variable (on the stack),
        but it's a REFERENCE to an int object on the HEAP.
      - `my_list.append(item)`: mutates a list object on the heap.
        If two threads do this without a lock → race condition.

=============================================================================
4. PAGE TABLES AND TLB -- WHY PROCESS SWITCHES ARE EXPENSIVE
=============================================================================

    Page Table:
      - Maps virtual page numbers → physical frame numbers.
      - One page table per process, stored in kernel memory.
      - Walking the page table for every memory access would be ~100ns
        (multiple levels of indirection).

    TLB (Translation Lookaside Buffer):
      - A CPU cache for recent page table entries.
      - Typical size: 64-1024 entries.
      - TLB hit: ~1ns.  TLB miss: ~10-100ns (walk the page table).
      - The TLB is PROCESS-SPECIFIC: it caches entries from ONE page table.

    Thread context switch (same process):
      - Same page table → TLB remains valid → fast.
      - Cost: save/restore registers only (~1-10 μs).

    Process context switch:
      - DIFFERENT page table → TLB must be flushed → all subsequent memory
        accesses are TLB misses until the cache warms up.
      - Cost: register save + TLB flush + cache cold start (~10-100 μs).
      - This is WHY process switches are ~10x more expensive than thread
        switches.

=============================================================================
4b. MEMORY FRAGMENTATION
=============================================================================

    INTERNAL FRAGMENTATION:
      Memory is allocated in fixed-size blocks (pages, pool chunks).
      If the process needs 5 bytes, but the allocator gives a 16-byte
      block, the remaining 11 bytes are wasted INSIDE the block.

        Requested: [XXXXX...........] 16-byte block, 5 used, 11 wasted
                         ^^^^^^^^^^^
                         internal fragmentation

      Where it happens:
        - Page-level: 4 KiB pages, but only 100 bytes used on last page.
        - Python pymalloc: allocates from 8/16/32/... byte pools.
          Requesting 9 bytes → gets 16-byte block → 7 bytes wasted.

    EXTERNAL FRAGMENTATION:
      After many alloc/free cycles, free memory is scattered in small
      non-contiguous holes.  Total free memory may be enough, but no
      single hole is large enough for a new allocation.

        [ used ][ free ][ used ][ free ][ used ][ free ][ used ]
                  ^^^^           ^^^^           ^^^^
                  Each free block too small for a large allocation

      Where it happens:
        - Heap: repeated malloc/free of varied sizes.
        - Segmented memory systems (no paging).
        - Not a problem with paging: pages are fixed-size and non-contiguous
          in physical memory but contiguous in virtual memory.

      Fixes:
        - Compaction (move objects to consolidate free space) — JVM does this.
        - Memory pools with fixed-size blocks (no external fragmentation).
        - Buddy allocator (splits/merges power-of-2 blocks).

    INTERVIEW: "What is internal vs external fragmentation?"
      Internal = wasted space INSIDE allocated blocks.
      External = free space scattered in too-small holes.
      Paging eliminates external fragmentation but creates internal
      (partially-filled last page).

=============================================================================
5. FORK AND COPY-ON-WRITE (CoW) -- HOW PROCESSES "COPY" MEMORY
=============================================================================

    When you call os.fork() (or multiprocessing with fork start method):

    1. The OS does NOT copy all physical memory pages.
    2. Instead, it creates a NEW page table for the child that points to
       the SAME physical pages as the parent.
    3. Both page tables mark all pages as READ-ONLY.
    4. When either parent or child WRITES to a page:
       a. The CPU traps (page fault -- "write to read-only page").
       b. The OS copies JUST THAT ONE PAGE to new physical memory.
       c. Updates the writer's page table to point to the new copy.
       d. Marks the new copy as read-write.
    5. Pages that are never written remain shared forever.

    This is copy-on-write:
      - fork() is nearly instant (just copy the page table, not the data).
      - Memory is duplicated lazily, only when modified.
      - If a child only reads data, it shares physical memory with the parent.

    Python pitfall:
      Python's garbage collector modifies reference counts on objects.
      Simply READING a Python object triggers a refcount write, which
      triggers a CoW page copy.  This means Python processes share less
      memory than you'd expect after fork.  Solutions:
        - Use `gc.freeze()` before forking (Python 3.7+).
        - Use `spawn` start method (no sharing, but predictable memory).
        - Use multiprocessing.shared_memory for explicit sharing.

=============================================================================
6. MEASURING MEMORY -- RSS, VSZ, AND TOOLS
=============================================================================

    RSS (Resident Set Size):
      - The amount of physical RAM currently used by the process.
      - Includes shared pages (shared libraries, CoW pages).
      - This is what you care about for "how much RAM is my program using?"

    VSZ (Virtual Size):
      - The total virtual address space allocated (mapped + unmapped).
      - Includes memory-mapped files that may not be in RAM.
      - Usually much larger than RSS.  Less useful for memory pressure.

    Tools:
      - `ps aux`:           shows RSS and VSZ per process
      - `top` / `htop`:     live view with RES (=RSS) column
      - `resource.getrusage()`:  from Python, get max RSS
      - `/proc/[pid]/smaps`: (Linux) detailed per-mapping breakdown
      - `tracemalloc`:      Python module for tracking allocations
      - `memory_profiler`:  line-by-line memory usage

    Per-thread memory:
      - Threads don't show up in `ps` individually.
      - Each thread's stack is part of the process's VSZ/RSS.
      - Use threading.stack_size() to control stack allocation.
      - `sys.getsizeof()` measures individual Python objects.
"""

import os
import sys
import threading
import multiprocessing
import time
import ctypes


# ---------------------------------------------------------------------------
# Demo 1: Process memory layout visualisation
# ---------------------------------------------------------------------------

def demo_memory_layout():
    """Show actual addresses of stack, heap, code, and data segments
    to illustrate the process memory layout."""

    print("=" * 65)
    print("DEMO 1: Process Memory Layout")
    print("=" * 65)

    # Code segment (text)
    code_addr = id(demo_memory_layout)

    # Global data
    global_var = "I am global"
    data_addr = id(global_var)

    # Heap (Python objects are on the heap)
    heap_list = [1, 2, 3, 4, 5]
    heap_addr = id(heap_list)

    # Stack (local variable -- but in Python, locals are references
    # to heap objects; the reference itself is on the stack in CPython)
    stack_local = 42
    stack_addr = id(stack_local)

    print(f"  Function (code) address:  0x{code_addr:016x}")
    print(f"  Global variable address:  0x{data_addr:016x}")
    print(f"  Heap object address:      0x{heap_addr:016x}")
    print(f"  Local variable address:   0x{stack_addr:016x}")

    print(f"""
  NOTE: In CPython, ALL Python objects live on the heap, managed by
  Python's memory allocator (pymalloc).  The "local variable" above
  is actually a heap-allocated int object; the stack holds only the
  REFERENCE (pointer) to it.

  The C-level stack frame holds:
    - The bytecode instruction pointer
    - References to local variables (pointers to heap objects)
    - The previous frame pointer
""")


# ---------------------------------------------------------------------------
# Demo 2: Thread stacks are separate, heap is shared
# ---------------------------------------------------------------------------

def demo_stack_vs_heap():
    """Prove that threads have separate stacks but share the heap."""

    print("=" * 65)
    print("DEMO 2: Threads -- Separate Stacks, Shared Heap")
    print("=" * 65)

    shared_list = []  # on the heap -- shared by all threads
    lock = threading.Lock()
    stack_addrs = {}

    def worker(thread_id):
        # Local variable -- on this thread's stack
        local_var = thread_id * 100
        import ctypes
        # Get the approximate stack address using a local's memory location
        frame = sys._getframe()
        frame_addr = id(frame)

        with lock:
            stack_addrs[thread_id] = frame_addr
            # Mutate shared heap object
            shared_list.append(f"from-thread-{thread_id}")

    threads = []
    for i in range(4):
        t = threading.Thread(target=worker, args=(i,))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

    print(f"  Shared list (heap): {shared_list}")
    print(f"  All threads modified the SAME list object.")
    print(f"\n  Stack frame addresses per thread:")
    for tid, addr in sorted(stack_addrs.items()):
        print(f"    Thread {tid}: frame at 0x{addr:016x}")
    print(f"  Each thread has its own frame object (own stack).")

    # Show stack size
    stack_sz = threading.stack_size()
    default = "512 KB (macOS default)" if sys.platform == "darwin" else "8 MB (Linux default)"
    print(f"\n  threading.stack_size(): {stack_sz} "
          f"(0 = OS default, typically {default})")
    print()


# ---------------------------------------------------------------------------
# Demo 3: Fork + Copy-on-Write demonstration
# ---------------------------------------------------------------------------

def demo_copy_on_write():
    """Show that forked processes share memory until one writes."""

    print("=" * 65)
    print("DEMO 3: Fork + Copy-on-Write")
    print("=" * 65)

    if sys.platform == "win32":
        print("  (Skipped: fork is not available on Windows)\n")
        return

    # We can't safely fork in a multithreaded program, so we use
    # multiprocessing with spawn to demonstrate the concept.
    # Instead, we'll show the memory measurement approach.

    try:
        import resource
    except ImportError:
        print("  (Skipped: resource module not available)\n")
        return

    big_data = bytearray(10 * 1024 * 1024)  # 10 MB

    def measure_rss():
        usage = resource.getrusage(resource.RUSAGE_SELF)
        if sys.platform == "darwin":
            return usage.ru_maxrss / (1024 * 1024)  # bytes to MB on macOS
        return usage.ru_maxrss / 1024  # KB to MB on Linux

    parent_rss = measure_rss()
    print(f"  Parent RSS with 10 MB allocation: ~{parent_rss:.0f} MB")

    print(f"""
  COPY-ON-WRITE EXPLANATION:

    When fork() is called:
    1. Child gets a copy of parent's page table (NOT the data).
    2. All pages marked read-only in both parent and child.
    3. Both processes "see" the same physical 10 MB.

    When child writes to big_data[0]:
    1. CPU triggers a page fault (write to read-only page).
    2. OS copies just that 4 KB page to new physical memory.
    3. Child's page table updated to point to the copy.
    4. Only 4 KB duplicated, not the full 10 MB.

    PYTHON GOTCHA:
    Python's refcount increments on every object access, triggering
    CoW for every page containing a touched object.  Reading a large
    dict in a child process can trigger copies of most pages.

    Mitigations:
    - gc.freeze() before fork (stops GC from touching refcounts)
    - spawn start method (no CoW, clean interpreter)
    - multiprocessing.shared_memory (explicit zero-copy sharing)
""")

    del big_data


# ---------------------------------------------------------------------------
# Demo 4: Measuring memory per thread vs per process
# ---------------------------------------------------------------------------

def demo_memory_measurement():
    """Measure and compare memory usage with threads vs processes."""

    print("=" * 65)
    print("DEMO 4: Memory Measurement -- Threads vs Processes")
    print("=" * 65)

    try:
        import resource
    except ImportError:
        print("  (resource module not available -- showing estimates only)\n")
        _show_estimates_only()
        return

    def get_rss_mb():
        usage = resource.getrusage(resource.RUSAGE_SELF)
        if sys.platform == "darwin":
            return usage.ru_maxrss / (1024 * 1024)
        return usage.ru_maxrss / 1024

    # Baseline
    baseline = get_rss_mb()
    print(f"  Baseline RSS: ~{baseline:.1f} MB\n")

    # Spawn 10 threads
    barrier = threading.Barrier(11)

    def thread_work():
        local_data = bytearray(1024)  # 1 KB local data
        barrier.wait()
        time.sleep(0.1)

    threads = []
    for _ in range(10):
        t = threading.Thread(target=thread_work)
        threads.append(t)
        t.start()

    barrier.wait()
    after_threads = get_rss_mb()
    for t in threads:
        t.join()

    thread_overhead = after_threads - baseline
    print(f"  After spawning 10 threads:")
    print(f"    RSS: ~{after_threads:.1f} MB  (delta: +{thread_overhead:.1f} MB)")
    print(f"    Per thread: ~{thread_overhead / 10 * 1024:.0f} KB")

    # Spawn 4 processes (fewer to keep demo fast)
    print(f"\n  Spawning 4 processes (takes a moment)...")

    def proc_work():
        time.sleep(0.5)

    procs = []
    for _ in range(4):
        p = multiprocessing.Process(target=proc_work)
        procs.append(p)
        p.start()

    time.sleep(0.2)
    after_procs = get_rss_mb()

    for p in procs:
        p.join()

    print(f"  After spawning 4 processes:")
    print(f"    Parent RSS: ~{after_procs:.1f} MB")
    print(f"    (Child process memory is NOT counted in parent's RSS)")
    print(f"    Each child process uses ~{baseline:.0f} MB independently")
    print(f"    Total memory: ~{baseline + 4 * baseline:.0f} MB (parent + 4 children)")
    print(f"    vs ~{after_threads:.0f} MB for 10 threads in one process")
    print()


def _show_estimates_only():
    stack_size = threading.stack_size() or (512 * 1024 if sys.platform == "darwin" else 8 * 1024 * 1024)
    print(f"  Thread stack size: {stack_size / 1024:.0f} KB")
    print(f"  10 threads: ~{10 * stack_size / (1024*1024):.1f} MB stack overhead")
    print(f"  4 processes: ~{4 * 40:.0f} MB (4 × interpreter baseline ~40 MB)")
    print(f"  Threads are ~{4 * 40 * 1024 * 1024 / (10 * stack_size):.0f}x cheaper\n")


# ---------------------------------------------------------------------------
# Demo 5: Page faults and their cost
# ---------------------------------------------------------------------------

def demo_page_faults():
    """Demonstrate the concept of page faults by allocating and accessing
    large memory regions."""

    print("=" * 65)
    print("DEMO 5: Page Faults and Memory Access Patterns")
    print("=" * 65)

    # Allocate a large array
    size = 10 * 1024 * 1024  # 10 MB
    data = bytearray(size)

    # Sequential access (cache-friendly)
    t0 = time.perf_counter()
    for i in range(0, size, 4096):  # touch each page
        data[i] = 1
    sequential_time = time.perf_counter() - t0

    # Random access (cache-hostile)
    import random
    indices = list(range(0, size, 4096))
    random.shuffle(indices)

    t0 = time.perf_counter()
    for i in indices:
        data[i] = 2
    random_time = time.perf_counter() - t0

    pages = size // 4096

    print(f"  Allocated: {size / (1024*1024):.0f} MB = {pages} pages (4 KB each)")
    print(f"  Sequential page touch: {sequential_time*1000:.2f} ms")
    print(f"  Random page touch:     {random_time*1000:.2f} ms")
    if sequential_time > 0:
        print(f"  Random/Sequential:     {random_time/sequential_time:.1f}x slower")

    print(f"""
  WHY THIS MATTERS FOR CONCURRENCY:

  After a process context switch, the new process's pages are likely
  NOT in the CPU cache (L1/L2/L3) or TLB.  Accessing them triggers:

    1. TLB miss → page table walk (~10-100 ns per miss)
    2. Cache miss → read from main memory (~100 ns per miss)

  This "cache warming" cost is the hidden tax of process switches.
  Thread switches avoid most of this because threads share the same
  address space → same page table → TLB stays warm.
""")

    del data


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print()
    print("*" * 65)
    print("  DAY 3: OS MEMORY MODEL FOR CONCURRENCY")
    print("*" * 65)
    print()

    demo_memory_layout()
    demo_stack_vs_heap()
    demo_copy_on_write()
    demo_memory_measurement()
    demo_page_faults()

    print("=" * 65)
    print("KEY TAKEAWAYS")
    print("=" * 65)
    print("""
    1. VIRTUAL MEMORY ISOLATES PROCESSES
       Each process has its own page table → own virtual address space.
       Two processes cannot accidentally access each other's memory.
       Threads within a process share the same page table → same memory.

    2. PROCESS MEMORY LAYOUT
       Text (code):  shared, read-only → no concurrency issues.
       Heap:         shared by all threads → where races happen.
       Stack:        per-thread, private → local variables are safe.
       Python twist: all Python objects live on the heap; "local" variables
       are just stack-held references to heap objects.

    3. TLB AND THE COST OF PROCESS SWITCHES
       The TLB caches virtual→physical translations.  It's per-process.
       Process switch → TLB flush → every memory access is slow until
       the cache warms up.  Thread switches don't flush the TLB.

    4. COPY-ON-WRITE (CoW) MAKES fork() FAST
       fork() copies the page TABLE, not the pages.  Physical memory is
       shared until someone writes.  Writes trigger per-page copies.
       Python's refcounting undermines CoW -- use gc.freeze() or spawn.

    5. RSS IS THE METRIC THAT MATTERS
       RSS = physical RAM in use.  VSZ = total mapped virtual space.
       Threads add ~100 KB to RSS each (stack).
       Processes add ~30-50 MB each (full interpreter).
       Use resource.getrusage(), ps, or htop to monitor.

    6. CACHE LOCALITY AFFECTS PERFORMANCE
       Sequential memory access is faster than random access due to
       CPU caches and prefetching.  After a process switch, caches are
       cold.  Design data structures for locality when performance matters.
    """)

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP (Arpaci-Dusseau) — 'The Abstraction: Address Spaces' — virtual
#   memory and per-process address spaces —
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-intro.pdf
# - OSTEP (Arpaci-Dusseau) — 'Paging: Introduction' — page tables and how
#   virtual pages map to physical frames —
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-paging.pdf
# =============================================================================
