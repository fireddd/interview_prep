"""
Exercise -- Day 20: Page Faults
====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_20.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the difference between a minor and a major page fault?
    A) Minor faults are caused by user code; major faults by kernel code
    B) Minor faults are resolved without disk I/O (page already in memory);
       major faults require reading from disk
    C) Minor faults happen in user space; major faults in kernel space
    D) Minor faults affect one page; major faults affect multiple pages

Q2: In demand paging, when is a page actually loaded into physical memory?
    A) When the process calls malloc() or mmap()
    B) When the linker resolves the symbol at load time
    C) On first access -- the allocation only creates a virtual mapping,
       and the actual frame is allocated on the first page fault
    D) During process creation, before main() runs

Q3: How does copy-on-write (COW) work after fork()?
    A) The child immediately gets a full copy of the parent's memory
    B) Parent and child share the same physical pages marked read-only;
       a write triggers a page fault that duplicates only the written page
    C) The parent's pages are moved to the child, and the parent gets new ones
    D) Both processes share pages with no protection -- writes are visible
       to both

Q4: What is the typical latency cost of a minor page fault versus a
    major page fault?
    A) Minor: ~1 ns, Major: ~1 us
    B) Minor: ~1-10 us (TLB fill, page table walk), Major: ~1-10 ms
       (disk seek + read)
    C) Minor: ~100 ns, Major: ~100 us
    D) Both cost the same -- about 10 us

Q5: When a process calls mmap() with MAP_PRIVATE on a file, what happens
    to the mapped pages initially?
    A) The entire file is read into memory immediately
    B) Pages are lazily allocated -- the kernel sets up the virtual mapping
       but no physical pages are allocated until each page is accessed
    C) Only the first page is loaded; the rest are prefetched in the background
    D) The file's pages are shared directly with the page cache and are
       never copied

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  A minor fault means the page is already somewhere in physical
        memory (e.g., in the page cache or a zero page was needed) and the
        kernel just needs to update the page table. A major fault means
        the data must be fetched from disk (swap or file), incurring I/O
        latency. In HFT, major faults are catastrophic for latency.

Q2 = C  Demand paging defers physical allocation until first use. When you
        call mmap() or even brk(), the kernel only creates the VMA
        (virtual memory area). The first access triggers a page fault,
        and the handler allocates a frame and maps it. This is why
        malloc(1GB) can succeed even without 1GB of free RAM.

Q3 = B  After fork(), both parent and child share the same physical pages,
        all marked read-only. When either process writes to a page, the
        MMU raises a page fault. The handler allocates a new frame, copies
        the original page's content into it, and maps the new frame as
        writable for the faulting process. This is copy-on-write.

Q4 = B  Minor faults cost 1-10 us: the handler must walk the page table,
        possibly allocate a frame, zero it or find it in the page cache,
        and update the PTE. Major faults cost 1-10 ms: they require a
        disk read (SSD ~100 us best case, HDD ~5-10 ms). In HFT systems,
        pages are pre-faulted (mlock + memset) to eliminate runtime faults.

Q5 = B  mmap() with MAP_PRIVATE sets up the VMA but allocates no physical
        pages. On first read, a minor fault maps the page from the page
        cache (shared with the file). On first write, a COW fault creates
        a private copy. This lazy allocation is why mmap() returns
        instantly even for multi-GB files.
"""

import math
import random
import collections
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Page Fault Handler Simulator
# =============================================================================
def page_fault_handler(page_accesses, physical_pages, swap_pages):
    """
    TODO: Simulate a page fault handler that classifies each access as
    a hit, minor fault, or major fault.

    Args:
        page_accesses: list of int -- sequence of virtual page numbers accessed
        physical_pages: set of int -- pages currently in physical memory
        swap_pages: set of int -- pages currently in swap (on disk)

    Returns:
        list of dict, one per access:
            {"page": int, "result": str, "physical_after": set}
        where result is one of:
            "hit"         -- page was already in physical memory
            "minor_fault" -- page not mapped but found in page cache / zero-fill
                             (page not in physical_pages and not in swap_pages)
            "major_fault" -- page had to be read from swap (was in swap_pages)

    Notes:
        - After a minor or major fault, the page is added to physical_pages.
        - After a major fault, the page is removed from swap_pages.
        - physical_pages has unlimited capacity in this simplified model.

    Example:
        page_fault_handler([0, 1, 0, 2], {0}, {1})
        -> [{"page": 0, "result": "hit", ...},
            {"page": 1, "result": "major_fault", ...},
            {"page": 0, "result": "hit", ...},
            {"page": 2, "result": "minor_fault", ...}]
    """
    pass


# =============================================================================
# EXERCISE 2: Demand Paging Simulator
# =============================================================================
def demand_paging_simulator(virtual_pages, access_sequence):
    """
    TODO: Simulate demand paging -- pages are only loaded on first access.

    Args:
        virtual_pages: int -- total number of virtual pages in the process
        access_sequence: list of int -- sequence of page numbers accessed

    Returns:
        dict with keys:
            "events": list of dict, one per access:
                {"page": int, "fault": bool, "resident_set": list of int}
            "total_faults": int
            "final_resident": list of int -- pages in memory at end
            "fault_rate": float -- total_faults / len(access_sequence)

    Notes:
        - Initially no pages are resident (memory is empty).
        - On first access to a page, a demand fault occurs and the page
          is loaded into memory.
        - Subsequent accesses to the same page are hits (no fault).
        - There is no eviction in this simplified model (unlimited memory).

    Example:
        demand_paging_simulator(8, [0, 3, 0, 5, 3, 7])
        -> {"total_faults": 4, "fault_rate": 0.667, ...}
           (faults on pages 0, 3, 5, 7; hits on second access to 0 and 3)
    """
    pass


# =============================================================================
# EXERCISE 3: Copy-on-Write Simulator
# =============================================================================
def cow_simulator(initial_pages, operations):
    """
    TODO: Simulate copy-on-write behavior after a fork().

    Args:
        initial_pages: dict of {page_num: content_str} -- the parent's pages
            at fork time
        operations: list of tuples:
            ("read", "parent"|"child", page_num)
            ("write", "parent"|"child", page_num, new_content)

    Returns:
        dict with keys:
            "events": list of dict per operation:
                {"op": str, "process": str, "page": int,
                 "cow_fault": bool, "pages_copied": int}
            "total_cow_faults": int
            "total_pages_copied": int
            "parent_pages": dict -- final parent page->content mapping
            "child_pages": dict -- final child page->content mapping
            "shared_pages": list of int -- pages still shared at end

    Notes:
        - After fork(), parent and child share all pages (marked read-only).
        - Reads never cause a COW fault.
        - A write by either process to a shared page triggers a COW fault:
          the page is duplicated and each process gets its own copy.
        - A write to an already-private page (previously COW'd) is not a fault.
        - Track which pages are shared vs private for each process.

    Example:
        cow_simulator({0: "A", 1: "B"}, [("read", "child", 0),
            ("write", "child", 0, "X")])
        -> total_cow_faults=1, child_pages={0: "X", 1: "B"}, shared=[1]
    """
    pass


# =============================================================================
# EXERCISE 4: Working Set Estimator
# =============================================================================
def working_set_estimator(access_sequence, window_size):
    """
    TODO: Compute the working set at each point in an access sequence.

    The working set W(t, delta) is the set of distinct pages accessed
    in the time window [t - delta + 1, t].

    Args:
        access_sequence: list of int -- page numbers accessed over time
        window_size: int -- the window (delta) for the working set

    Returns:
        list of dict, one per time step t (0-indexed):
            {"time": int, "page_accessed": int,
             "working_set": set of int, "working_set_size": int}

    Notes:
        - At time t, the working set includes all distinct pages accessed
          in the last window_size accesses (from max(0, t-window_size+1) to t).
        - The working set size determines how much physical memory the
          process needs to avoid thrashing.
        - If working_set_size > available_frames, the process will thrash.

    Example:
        working_set_estimator([1, 2, 3, 1, 2, 4, 1], window_size=3)
        -> at t=0: ws={1}, size=1
           at t=1: ws={1,2}, size=2
           at t=2: ws={1,2,3}, size=3
           at t=3: ws={2,3,1}, size=3
           at t=4: ws={3,1,2}, size=3
           at t=5: ws={1,2,4}, size=3
           at t=6: ws={2,4,1}, size=3
    """
    pass


# =============================================================================
# EXERCISE 5: Page Fault Rate Calculator
# =============================================================================
def page_fault_rate(num_frames, num_pages, access_sequence, algorithm="lru"):
    """
    TODO: Given a fixed number of physical frames and an access sequence,
    calculate the page fault rate using LRU or FIFO replacement.

    Args:
        num_frames: int -- number of physical frames available
        num_pages: int -- total number of distinct virtual pages
        access_sequence: list of int -- sequence of page accesses
        algorithm: str -- "lru" or "fifo"

    Returns:
        dict with keys:
            "total_accesses": int
            "total_faults": int
            "fault_rate": float (faults / accesses)
            "events": list of dict per access:
                {"page": int, "fault": bool, "evicted": int or None,
                 "frames": list of int}

    Notes:
        - LRU evicts the least recently used page when frames are full.
        - FIFO evicts the page that was loaded earliest.
        - A fault occurs when the accessed page is not in any frame.
        - On a fault with full frames, one page is evicted per the algorithm.
        - This directly shows why working set > frames causes thrashing.

    Example:
        page_fault_rate(3, 5, [0, 1, 2, 3, 0, 1, 4, 0, 1, 2], "lru")
        -> fault_rate ~0.7
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================

def solution_page_fault_handler(page_accesses, physical_pages, swap_pages):
    """Solution: Classify each page access as hit, minor fault, or major fault."""
    physical = set(physical_pages)
    swap = set(swap_pages)
    results = []

    print("  Page Fault Handler Simulation")
    print(f"  Initial physical pages: {sorted(physical)}")
    print(f"  Initial swap pages:     {sorted(swap)}")
    print(f"  {'Access':>8s}  {'Result':>14s}  {'Physical Pages'}")
    print(f"  {'-'*55}")

    for page in page_accesses:
        if page in physical:
            result = "hit"
        elif page in swap:
            result = "major_fault"
            swap.discard(page)
            physical.add(page)
        else:
            result = "minor_fault"
            physical.add(page)

        results.append({
            "page": page,
            "result": result,
            "physical_after": set(physical),
        })
        marker = "" if result == "hit" else " <--"
        print(f"  {page:>8d}  {result:>14s}  {sorted(physical)}{marker}")

    hits = sum(1 for r in results if r["result"] == "hit")
    minors = sum(1 for r in results if r["result"] == "minor_fault")
    majors = sum(1 for r in results if r["result"] == "major_fault")
    print(f"\n  Summary: {hits} hits, {minors} minor faults (~1-10 us each), "
          f"{majors} major faults (~1-10 ms each)")
    est_minor_us = minors * 5
    est_major_us = majors * 5000
    print(f"  Estimated latency impact: minor={est_minor_us} us, "
          f"major={est_major_us} us ({est_major_us/1000:.1f} ms)")

    return results


def solution_demand_paging_simulator(virtual_pages, access_sequence):
    """Solution: Track demand paging -- pages loaded only on first access."""
    resident = set()
    events = []
    total_faults = 0

    print("  Demand Paging Simulation")
    print(f"  Virtual pages: {virtual_pages}, Access sequence length: "
          f"{len(access_sequence)}")
    print(f"  {'Time':>6s}  {'Page':>6s}  {'Fault':>7s}  {'Resident Set'}")
    print(f"  {'-'*55}")

    for t, page in enumerate(access_sequence):
        fault = page not in resident
        if fault:
            resident.add(page)
            total_faults += 1

        events.append({
            "page": page,
            "fault": fault,
            "resident_set": sorted(resident),
        })
        marker = "FAULT" if fault else "hit"
        print(f"  {t:>6d}  {page:>6d}  {marker:>7s}  {sorted(resident)}")

    fault_rate = total_faults / len(access_sequence) if access_sequence else 0.0

    print(f"\n  Total faults: {total_faults}/{len(access_sequence)} "
          f"(rate: {fault_rate:.3f})")
    print(f"  Final resident set: {sorted(resident)} ({len(resident)} pages)")
    print(f"  Key insight: first access to each unique page always faults.")
    print(f"  In HFT, pre-fault with mlock()+memset() to eliminate "
          f"runtime demand faults.")

    return {
        "events": events,
        "total_faults": total_faults,
        "final_resident": sorted(resident),
        "fault_rate": fault_rate,
    }


def solution_cow_simulator(initial_pages, operations):
    """Solution: Simulate copy-on-write after fork()."""
    # After fork, both processes share the same pages
    shared = set(initial_pages.keys())
    parent_pages = dict(initial_pages)
    child_pages = dict(initial_pages)
    # Track which pages are private (COW'd) per process
    parent_private = set()
    child_private = set()

    events = []
    total_cow_faults = 0
    total_pages_copied = 0

    print("  Copy-on-Write Simulation")
    print(f"  Initial shared pages: {sorted(shared)}")
    print(f"  {'Op':>6s}  {'Process':>8s}  {'Page':>6s}  "
          f"{'COW Fault':>10s}  {'Detail'}")
    print(f"  {'-'*65}")

    for op in operations:
        op_type = op[0]
        process = op[1]
        page = op[2]
        cow_fault = False
        pages_copied = 0

        if op_type == "read":
            detail = f"read page {page} -> '{parent_pages[page]}'"
            if process == "child":
                detail = f"read page {page} -> '{child_pages[page]}'"

        elif op_type == "write":
            new_content = op[3]
            if page in shared:
                # COW fault: page is shared, writing causes duplication
                cow_fault = True
                pages_copied = 1
                total_cow_faults += 1
                total_pages_copied += 1
                shared.discard(page)

                if process == "parent":
                    parent_private.add(page)
                    child_private.add(page)
                    parent_pages[page] = new_content
                    detail = (f"COW! duplicated page {page}, "
                              f"parent writes '{new_content}'")
                else:
                    parent_private.add(page)
                    child_private.add(page)
                    child_pages[page] = new_content
                    detail = (f"COW! duplicated page {page}, "
                              f"child writes '{new_content}'")
            else:
                # Page already private, just write
                if process == "parent":
                    parent_pages[page] = new_content
                else:
                    child_pages[page] = new_content
                detail = f"write to private page {page} -> '{new_content}'"

        events.append({
            "op": op_type, "process": process, "page": page,
            "cow_fault": cow_fault, "pages_copied": pages_copied,
        })
        cow_str = "YES" if cow_fault else "no"
        print(f"  {op_type:>6s}  {process:>8s}  {page:>6d}  "
              f"{cow_str:>10s}  {detail}")

    still_shared = sorted(shared)
    print(f"\n  Total COW faults: {total_cow_faults}")
    print(f"  Total pages copied: {total_pages_copied}")
    print(f"  Still shared pages: {still_shared}")
    print(f"  Parent pages: {parent_pages}")
    print(f"  Child pages:  {child_pages}")
    print(f"  Memory saved by COW: {len(still_shared)} shared pages "
          f"x 4KB = {len(still_shared) * 4} KB")

    return {
        "events": events,
        "total_cow_faults": total_cow_faults,
        "total_pages_copied": total_pages_copied,
        "parent_pages": parent_pages,
        "child_pages": child_pages,
        "shared_pages": still_shared,
    }


def solution_working_set_estimator(access_sequence, window_size):
    """Solution: Compute working set at each time step."""
    results = []

    print("  Working Set Estimation")
    print(f"  Window size (delta): {window_size}")
    print(f"  Access sequence: {access_sequence}")
    print(f"  {'Time':>6s}  {'Page':>6s}  {'Window':>20s}  "
          f"{'Working Set':>20s}  {'Size':>6s}")
    print(f"  {'-'*70}")

    for t in range(len(access_sequence)):
        start = max(0, t - window_size + 1)
        window = access_sequence[start:t + 1]
        ws = set(window)

        results.append({
            "time": t,
            "page_accessed": access_sequence[t],
            "working_set": set(ws),
            "working_set_size": len(ws),
        })
        print(f"  {t:>6d}  {access_sequence[t]:>6d}  "
              f"{str(window):>20s}  {str(sorted(ws)):>20s}  {len(ws):>6d}")

    sizes = [r["working_set_size"] for r in results]
    avg_ws = sum(sizes) / len(sizes) if sizes else 0
    max_ws = max(sizes) if sizes else 0

    print(f"\n  Average working set size: {avg_ws:.1f} pages")
    print(f"  Maximum working set size: {max_ws} pages")
    print(f"  To avoid thrashing, allocate >= {max_ws} frames to this process.")
    print(f"  In HFT: working set should fit in LLC (L3 cache) for hot paths.")

    return results


def solution_page_fault_rate(num_frames, num_pages, access_sequence,
                             algorithm="lru"):
    """Solution: Calculate page fault rate using LRU or FIFO replacement."""
    frames = []  # ordered list of pages in frames
    events = []
    total_faults = 0

    print(f"  Page Fault Rate Calculator ({algorithm.upper()} replacement)")
    print(f"  Frames: {num_frames}, Pages: {num_pages}, "
          f"Accesses: {len(access_sequence)}")
    print(f"  {'Time':>6s}  {'Page':>6s}  {'Fault':>7s}  "
          f"{'Evicted':>8s}  {'Frames'}")
    print(f"  {'-'*60}")

    for t, page in enumerate(access_sequence):
        fault = page not in frames
        evicted = None

        if fault:
            total_faults += 1
            if len(frames) >= num_frames:
                # Evict based on algorithm
                if algorithm == "lru":
                    evicted = frames.pop(0)  # front = least recently used
                elif algorithm == "fifo":
                    evicted = frames.pop(0)  # front = first in
            frames.append(page)
        else:
            if algorithm == "lru":
                # Move accessed page to end (most recently used)
                frames.remove(page)
                frames.append(page)

        events.append({
            "page": page,
            "fault": fault,
            "evicted": evicted,
            "frames": list(frames),
        })
        fault_str = "FAULT" if fault else "hit"
        evict_str = str(evicted) if evicted is not None else "-"
        print(f"  {t:>6d}  {page:>6d}  {fault_str:>7s}  "
              f"{evict_str:>8s}  {frames}")

    fault_rate = total_faults / len(access_sequence) if access_sequence else 0

    print(f"\n  Total faults: {total_faults}/{len(access_sequence)}")
    print(f"  Fault rate: {fault_rate:.3f} ({fault_rate*100:.1f}%)")

    # Show what happens with different frame counts
    print(f"\n  Fault rate vs frame count (same access pattern):")
    for nf in range(1, num_pages + 1):
        fr = []
        faults = 0
        for p in access_sequence:
            if p not in fr:
                faults += 1
                if len(fr) >= nf:
                    fr.pop(0)
                fr.append(p)
            else:
                if algorithm == "lru":
                    fr.remove(p)
                    fr.append(p)
        rate = faults / len(access_sequence)
        bar = "#" * int(rate * 30)
        print(f"    {nf:>2d} frames: {rate:.3f} {bar}")

    return {
        "total_accesses": len(access_sequence),
        "total_faults": total_faults,
        "fault_rate": fault_rate,
        "events": events,
    }


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 20: PAGE FAULTS")
    print("=" * 60)

    print("\n--- Solution 1: Page Fault Handler Simulator ---")
    solution_page_fault_handler(
        page_accesses=[0, 1, 2, 0, 3, 4, 1, 5, 0, 2],
        physical_pages={0, 2},
        swap_pages={1, 4},
    )

    print("\n--- Solution 2: Demand Paging Simulator ---")
    solution_demand_paging_simulator(
        virtual_pages=8,
        access_sequence=[0, 3, 0, 5, 3, 7, 1, 5, 0, 7, 2, 6],
    )

    print("\n--- Solution 3: Copy-on-Write Simulator ---")
    solution_cow_simulator(
        initial_pages={0: "code_text", 1: "global_data", 2: "heap_A",
                       3: "heap_B", 4: "stack"},
        operations=[
            ("read", "child", 0),
            ("read", "parent", 1),
            ("write", "child", 2, "child_heap_A"),
            ("write", "parent", 4, "parent_stack_new"),
            ("read", "child", 1),
            ("write", "child", 4, "child_stack_new"),
            ("write", "parent", 2, "parent_heap_A_v2"),
            ("read", "child", 0),
        ],
    )

    print("\n--- Solution 4: Working Set Estimator ---")
    solution_working_set_estimator(
        access_sequence=[1, 2, 3, 1, 2, 4, 1, 5, 5, 1, 3, 3],
        window_size=4,
    )

    print("\n--- Solution 5: Page Fault Rate Calculator ---")
    # Classic Belady's anomaly-prone sequence
    solution_page_fault_rate(
        num_frames=3,
        num_pages=5,
        access_sequence=[0, 1, 2, 3, 0, 1, 4, 0, 1, 2, 3, 4],
        algorithm="lru",
    )

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
