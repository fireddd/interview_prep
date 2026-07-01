"""
Exercise -- Day 17: Virtual Memory
====================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_17.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: On x86-64, how large is the virtual address space per process
    versus the typical physical address space?
    A) Virtual: 2^32 bytes, Physical: 2^32 bytes
    B) Virtual: 2^48 bytes (canonical), Physical: up to 2^52 bytes
    C) Virtual: 2^64 bytes, Physical: 2^48 bytes
    D) Virtual and physical are both 2^48 bytes

Q2: What happens when a process accesses a virtual address that has no
    valid mapping in the page table?
    A) The CPU silently returns zero
    B) The MMU raises a page fault; the OS decides whether to deliver
       SIGSEGV or handle it (e.g., demand paging)
    C) The process is immediately killed by the CPU
    D) The access is redirected to physical address 0x0

Q3: Which of the following is NOT a benefit of virtual memory?
    A) Process isolation -- one process cannot access another's memory
    B) Memory overcommit -- sum of virtual allocations can exceed physical RAM
    C) Eliminates the need for a TLB entirely
    D) Simplified linking -- every process can use the same virtual addresses

Q4: With a 4 KB page size, how many bits of a virtual address form the
    page offset?
    A) 10 bits
    B) 12 bits
    C) 14 bits
    D) 21 bits

Q5: What is the primary role of the MMU (Memory Management Unit)?
    A) Scheduling which process runs next
    B) Translating virtual addresses to physical addresses using page tables
    C) Compressing memory pages to save RAM
    D) Managing the CPU cache hierarchy

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  x86-64 currently uses 48-bit canonical virtual addresses (256 TB),
        with physical address space up to 52 bits depending on the CPU.
        The full 64-bit range is reserved for future expansion.

Q2 = B  The MMU traps to the OS via a page fault. The kernel's fault
        handler decides: if the address is valid but not yet backed
        (demand paging, mmap), it allocates a frame. Otherwise it
        sends SIGSEGV to the process.

Q3 = C  Virtual memory requires a TLB to cache translations and avoid
        the multi-level page walk on every access. The TLB is essential,
        not eliminated.

Q4 = B  4 KB = 2^12 bytes, so the low 12 bits of the virtual address
        are the offset within the page. The remaining upper bits form
        the virtual page number.

Q5 = B  The MMU is dedicated hardware that intercepts every memory access
        and translates the virtual address to a physical address using
        the page table base register (CR3 on x86). On a miss, it walks
        the page table or raises a fault.
"""

import os
import sys
import struct
import platform
import subprocess
import time
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Decompose Virtual Address
# =============================================================================
def exercise_1(virtual_address, page_size=4096):
    """
    TODO: Given a virtual address (int) and page size (int, power of 2),
    decompose it into:
        - page_number: the virtual page number (upper bits)
        - offset: the offset within the page (lower bits)

    Return a dict: {"page_number": int, "offset": int}

    Example: address=0x12345, page_size=4096 -> page_number=0x12, offset=0x345
    """
    pass


# =============================================================================
# EXERCISE 2: Simple Address Translation Table
# =============================================================================
def exercise_2():
    """
    TODO: Implement a simple address translation simulator.

    Build a class or use a dict to map virtual page numbers (VPN) to
    physical frame numbers (PFN). Then, given a full virtual address,
    translate it to a physical address.

    Steps:
        1. Create a mapping: {VPN: PFN} for at least 4 entries.
           e.g., {0: 5, 1: 9, 2: 1, 3: 14}
        2. Write a function translate(virtual_addr, page_size, mapping)
           that returns the physical address, or raises an exception
           if the VPN has no mapping (simulating a page fault).
        3. Test with several addresses and print the translations.

    Return the mapping dict and a list of (virtual_addr, physical_addr) tuples.
    """
    pass


# =============================================================================
# EXERCISE 3: Memory Layout Analyzer
# =============================================================================
def exercise_3():
    """
    TODO: Analyze the memory layout of the current process.

    On Linux: parse /proc/self/maps to identify regions
    On macOS: use `vmmap <pid>` or parse /proc alternatives

    For each region, extract:
        - start address, end address
        - permissions (rwxp)
        - description/label (stack, heap, code, etc.)

    Return a list of dicts with keys:
        "start", "end", "size", "perms", "label"

    If neither /proc/self/maps nor vmmap is available, fall back to
    showing known addresses of Python objects (globals, stack frame
    locals, heap-allocated objects) to illustrate the layout.
    """
    pass


# =============================================================================
# EXERCISE 4: Virtual Address Space Visualization
# =============================================================================
def exercise_4():
    """
    TODO: Create an ASCII visualization of a typical 48-bit virtual
    address space layout showing:
        - Kernel space (upper canonical half)
        - Stack (high user addresses, grows down)
        - Memory-mapped region
        - Heap (grows up)
        - BSS / Data / Text segments (low addresses)
        - Non-canonical hole in the middle

    Print the visualization and return it as a string.
    Label each region with its typical address range.
    """
    pass


# =============================================================================
# EXERCISE 5: Page Count Calculator
# =============================================================================
def exercise_5():
    """
    TODO: Write a function that, given an allocation size in bytes and
    a page size, calculates:
        1. Number of pages required (round up for partial pages)
        2. Internal fragmentation (wasted bytes in the last page)
        3. Total physical memory consumed (pages * page_size)

    Test with these allocations and page_size=4096:
        - 1 byte
        - 4096 bytes (exactly one page)
        - 4097 bytes
        - 1 MB (1048576 bytes)
        - 10000 bytes

    Return a list of dicts with keys:
        "alloc_size", "num_pages", "fragmentation", "total_memory"
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1(virtual_address, page_size=4096):
    """Decompose a virtual address into page number and offset."""
    import math
    offset_bits = int(math.log2(page_size))
    offset_mask = page_size - 1

    offset = virtual_address & offset_mask
    page_number = virtual_address >> offset_bits

    result = {"page_number": page_number, "offset": offset}
    print(f"  Address:     0x{virtual_address:016x}")
    print(f"  Page size:   {page_size} bytes ({offset_bits} offset bits)")
    print(f"  Page number: 0x{page_number:x} ({page_number})")
    print(f"  Offset:      0x{offset:x} ({offset})")
    return result


def solution_2():
    """Simple address translation with VPN -> PFN mapping."""
    PAGE_SIZE = 4096
    OFFSET_BITS = 12

    # Virtual page -> Physical frame mapping
    mapping = {0: 5, 1: 9, 2: 1, 3: 14, 7: 22}

    def translate(vaddr, page_size, page_table):
        vpn = vaddr >> OFFSET_BITS
        offset = vaddr & (page_size - 1)
        if vpn not in page_table:
            raise KeyError(f"Page fault: VPN {vpn} not mapped")
        pfn = page_table[vpn]
        paddr = (pfn << OFFSET_BITS) | offset
        return paddr

    test_addresses = [
        0x00000000,  # VPN 0, offset 0
        0x00000FFF,  # VPN 0, offset 4095
        0x00001234,  # VPN 1, offset 0x234
        0x00002000,  # VPN 2, offset 0
        0x00003ABC,  # VPN 3, offset 0xABC
        0x00007010,  # VPN 7, offset 0x10
    ]

    results = []
    print(f"  Page Table: {mapping}")
    print(f"  {'Virtual':>18s} -> {'Physical':>18s}   (VPN -> PFN)")
    print(f"  {'-'*60}")

    for vaddr in test_addresses:
        try:
            paddr = translate(vaddr, PAGE_SIZE, mapping)
            vpn = vaddr >> OFFSET_BITS
            pfn = mapping[vpn]
            print(f"  0x{vaddr:016x} -> 0x{paddr:016x}   ({vpn} -> {pfn})")
            results.append((vaddr, paddr))
        except KeyError as e:
            print(f"  0x{vaddr:016x} -> PAGE FAULT ({e})")

    # Test a fault
    try:
        translate(0x00005000, PAGE_SIZE, mapping)
    except KeyError as e:
        print(f"  0x{0x00005000:016x} -> PAGE FAULT ({e})")

    return mapping, results


def solution_3():
    """Analyze the memory layout of the current process."""
    regions = []

    if sys.platform == "linux":
        try:
            with open("/proc/self/maps", "r") as f:
                for line in f:
                    parts = line.strip().split()
                    addr_range = parts[0]
                    perms = parts[1]
                    start_s, end_s = addr_range.split("-")
                    start = int(start_s, 16)
                    end = int(end_s, 16)
                    label = parts[-1] if len(parts) > 5 else "[anon]"
                    # Classify
                    if "[stack" in label:
                        label = "stack"
                    elif "[heap" in label:
                        label = "heap"
                    elif "[vdso" in label:
                        label = "vdso"
                    elif "[vsyscall" in label:
                        label = "vsyscall"
                    regions.append({
                        "start": start,
                        "end": end,
                        "size": end - start,
                        "perms": perms,
                        "label": label,
                    })
        except FileNotFoundError:
            pass

    elif sys.platform == "darwin":
        # On macOS, use vmmap with a short summary
        pid = os.getpid()
        try:
            output = subprocess.check_output(
                ["vmmap", "--summary", str(pid)],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=5,
            )
            for line in output.splitlines():
                line = line.strip()
                if not line or line.startswith("=") or line.startswith("REGION"):
                    continue
                # Parse summary lines: REGION TYPE  START-END [SIZE] ...
                if "0x" in line.lower():
                    regions.append({
                        "start": 0, "end": 0, "size": 0,
                        "perms": "---",
                        "label": line[:40].strip(),
                    })
        except (subprocess.SubprocessError, FileNotFoundError):
            pass

    # Fallback: show addresses of known Python objects
    if not regions:
        import ctypes

        # Get addresses of various objects to illustrate memory regions
        code_addr = id(solution_3.__code__)
        global_addr = id(globals())
        heap_obj = [1, 2, 3]
        heap_addr = id(heap_obj)
        stack_var = 42
        # ctypes lets us get the real address from id()
        frame = sys._getframe()
        local_names = list(frame.f_locals.keys())

        regions = [
            {"start": id(os), "end": 0, "size": 0,
             "perms": "r--", "label": "module (os)"},
            {"start": code_addr, "end": 0, "size": 0,
             "perms": "r-x", "label": "code object"},
            {"start": global_addr, "end": 0, "size": 0,
             "perms": "rw-", "label": "globals dict"},
            {"start": heap_addr, "end": 0, "size": 0,
             "perms": "rw-", "label": "heap list [1,2,3]"},
        ]

    print(f"  Memory Layout ({len(regions)} regions found):")
    for r in regions[:15]:
        if r["start"]:
            print(f"    0x{r['start']:016x} - 0x{r['end']:016x}"
                  f"  {r['size']:>10,} bytes  {r['perms']}  {r['label']}")
        else:
            print(f"    {r['label']}")
    if len(regions) > 15:
        print(f"    ... and {len(regions) - 15} more regions")
    return regions


def solution_4():
    """ASCII visualization of 48-bit virtual address space layout."""
    viz = """
    48-bit Virtual Address Space Layout (x86-64)
    =============================================

    0xFFFFFFFFFFFF  +---------------------------+  <- Canonical upper bound
                    |     Kernel Space           |
                    |  (direct-mapped physmem,   |
                    |   vmalloc, modules, etc.)  |
    0xFFFF800000000000 +------------------------+  <- Kernel boundary
                    |                            |
                    |    Non-Canonical Hole       |
                    |  (addressing gap -- any     |
                    |   access here faults)       |
                    |                            |
    0x00007FFFFFFFFFFF +------------------------+  <- User space top
                    |         Stack              |
                    |    (grows downward)         |
                    |            |                |
                    |            v                |
                    +----------------------------+
                    |                            |
                    |   Memory-Mapped Region      |
                    |  (shared libs, mmap files)  |
                    |                            |
                    +----------------------------+
                    |            ^                |
                    |            |                |
                    |         Heap               |
                    |    (grows upward, brk/sbrk) |
                    +----------------------------+
                    |    BSS  (uninitialized)     |
                    +----------------------------+
                    |    Data (initialized)       |
                    +----------------------------+
                    |    Text (code, r-x)         |
    0x000000400000  +----------------------------+  <- Typical ELF base
                    |   (unmapped guard page)     |
    0x000000000000  +----------------------------+  <- NULL page (unmapped)

    Key observations for HFT:
    - Stack is at the top of user space, grows DOWN
    - Heap grows UP from after BSS
    - mmap region is between heap and stack
    - Kernel is in upper canonical half (KPTI swaps page tables)
    - The non-canonical hole is >16 million TB wide
    """

    print(viz)
    return viz


def solution_5():
    """Calculate pages needed and internal fragmentation."""
    import math

    PAGE_SIZE = 4096

    def calc_pages(alloc_size, page_size):
        num_pages = math.ceil(alloc_size / page_size)
        total_memory = num_pages * page_size
        fragmentation = total_memory - alloc_size
        return {
            "alloc_size": alloc_size,
            "num_pages": num_pages,
            "fragmentation": fragmentation,
            "total_memory": total_memory,
        }

    test_sizes = [
        1,
        4096,
        4097,
        1048576,     # 1 MB
        10000,
    ]

    results = []
    print(f"  Page size: {PAGE_SIZE} bytes")
    print(f"  {'Alloc Size':>12s}  {'Pages':>6s}  {'Fragmentation':>14s}  {'Total Memory':>13s}")
    print(f"  {'-'*52}")

    for size in test_sizes:
        info = calc_pages(size, PAGE_SIZE)
        results.append(info)
        print(f"  {size:>12,}  {info['num_pages']:>6}  "
              f"{info['fragmentation']:>12,} B  {info['total_memory']:>12,} B")

    # Summary stats
    total_requested = sum(r["alloc_size"] for r in results)
    total_consumed = sum(r["total_memory"] for r in results)
    total_wasted = total_consumed - total_requested
    print(f"\n  Total requested: {total_requested:>12,} B")
    print(f"  Total consumed:  {total_consumed:>12,} B")
    print(f"  Total wasted:    {total_wasted:>12,} B "
          f"({100*total_wasted/total_consumed:.1f}% overhead)")
    return results


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 17: VIRTUAL MEMORY")
    print("=" * 60)

    print("\n--- Solution 1: Decompose Virtual Address ---")
    solution_1(0x00007FFE12345678)
    print()
    solution_1(0x0000000000012345, page_size=4096)

    print("\n--- Solution 2: Address Translation Table ---")
    solution_2()

    print("\n--- Solution 3: Memory Layout Analyzer ---")
    solution_3()

    print("\n--- Solution 4: Virtual Address Space Visualization ---")
    solution_4()

    print("\n--- Solution 5: Page Count Calculator ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
