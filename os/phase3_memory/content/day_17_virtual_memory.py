#!/usr/bin/env python3
"""
Day 17: Virtual Memory - Address Spaces and Address Translation

=============================================================================
THEORY: VIRTUAL MEMORY FUNDAMENTALS
=============================================================================

Virtual memory is the single most important abstraction the OS provides for
memory management. Every process believes it has exclusive access to a large,
contiguous address space -- but this is an illusion maintained by the OS and
hardware working together.

WHY VIRTUAL MEMORY EXISTS
-------------------------
1. ISOLATION: Process A cannot read/write Process B's memory. A crash in one
   process cannot corrupt another. This is non-negotiable for system stability.

2. ABSTRACTION: Every process sees the same simple linear address space
   (0x0000... to 0x7FFF... on 64-bit). No need to know where physical memory
   is actually located or what other processes are doing.

3. OVERCOMMIT: The OS can promise more memory than physically exists.
   A process with 16GB virtual space might only use 200MB of physical RAM.
   Pages not currently needed can live on disk (swap).

4. SHARING: Multiple processes can map the same physical page (shared libs,
   mmap'd files) while each sees it at potentially different virtual addresses.

ADDRESS TRANSLATION FLOW
-------------------------

    Process generates        MMU (hardware)           Physical
    virtual address          translates               memory

    +------------------+     +------------------+     +------------------+
    | Virtual Address  | --> |  MMU             | --> | Physical Address |
    | 0x00007FFF1234   |     |  Page Table Walk |     | 0x0003A000 +     |
    |                  |     |  or TLB Hit      |     |  offset 0x234    |
    +------------------+     +------------------+     +------------------+
                                    |
                                    | On TLB miss or
                                    | page fault:
                                    v
                             +------------------+
                             |  OS Page Fault   |
                             |  Handler         |
                             |  - Load from disk|
                             |  - Allocate frame|
                             |  - Update PTE    |
                             +------------------+

PAGE SIZE AND ADDRESS DECOMPOSITION
------------------------------------
Standard page size: 4KB = 4096 bytes = 2^12 bytes

For a 48-bit virtual address (x86-64 uses 48 of 64 bits):

    |<---------- 36 bits ---------->|<-- 12 bits -->|
    |       Virtual Page Number     |  Page Offset  |
    |         (VPN)                 |               |

    - Page Offset: lower 12 bits (0-4095) -> byte within the page
    - Virtual Page Number: upper 36 bits -> identifies which page

    Example: Virtual address 0x00007FFF12345678
    - Binary offset (lower 12 bits): 0x678 = byte 1656 within the page
    - VPN (upper bits): 0x00007FFF12345 -> which page

VIRTUAL ADDRESS SPACE LAYOUT (typical 64-bit Linux process)
-------------------------------------------------------------

    0xFFFFFFFFFFFFFFFF  +-------------------+
                        |   Kernel Space    |  (upper half, inaccessible
                        |                   |   from userspace)
    0xFFFF800000000000  +-------------------+
                        |                   |
                        |   Non-canonical   |  (addresses that cause fault
                        |   hole            |   -- bits 48-63 must match
                        |                   |   bit 47)
                        |                   |
    0x00007FFFFFFFFFFF  +-------------------+
                        |      Stack        |  grows downward
                        |        |          |
                        |        v          |
                        +-------------------+
                        |                   |
                        |   mmap region     |  shared libs, mmap files
                        |                   |
                        +-------------------+
                        |        ^          |
                        |        |          |
                        |      Heap         |  grows upward (brk/sbrk)
                        +-------------------+
                        |      BSS          |  uninitialized globals
                        +-------------------+
                        |      Data         |  initialized globals
                        +-------------------+
                        |      Text         |  executable code (read-only)
    0x0000000000400000  +-------------------+
                        |   Unmapped        |  NULL pointer guard
    0x0000000000000000  +-------------------+

HFT RELEVANCE
-------------
- Understanding virtual memory is the foundation for TLB optimization
- TLB misses add 10-100ns latency per miss -- unacceptable in hot paths
- Huge pages (2MB/1GB) reduce TLB pressure by covering more memory per entry
- Memory-mapped I/O (mmap) for market data feeds relies on virtual memory
- NUMA-aware allocation requires understanding physical memory placement
- Lock-free data structures must understand cache line alignment (virtual
  addresses determine cache behavior)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "What is virtual memory and why does it exist?"
A1: Virtual memory is a hardware+OS abstraction that gives each process the
    illusion of a private, contiguous address space. It exists for three
    reasons: (1) Isolation -- processes cannot corrupt each other's memory,
    (2) Abstraction -- programs don't need to know physical memory layout,
    (3) Efficiency -- the OS can overcommit memory and page unused data to
    disk. The MMU hardware translates virtual addresses to physical addresses
    on every memory access, using page tables maintained by the OS.

Q2: "Walk through what happens when a process accesses a virtual address."
A2: (1) CPU generates a virtual address. (2) MMU checks the TLB (translation
    lookaside buffer) for a cached mapping. (3) On TLB hit: physical address
    is immediately available (~1 cycle). (4) On TLB miss: MMU walks the page
    table (4 memory accesses on x86-64). (5) If the page table entry has
    present=1: translation completes, TLB is populated. (6) If present=0:
    page fault -- the OS handles it by loading the page from disk (major fault)
    or allocating a zero page (minor fault), updating the PTE, then retrying
    the instruction.

Q3: "What's the difference between virtual and physical address space?"
A3: Virtual address space is per-process and can be much larger than physical
    memory. Two processes can have the same virtual address 0x7FFF1000 mapping
    to completely different physical frames. Physical address space is the
    actual hardware memory (RAM + memory-mapped I/O). The kernel manages the
    mapping between them via page tables. On x86-64, virtual addresses are
    48 bits (256TB), while physical address space depends on the hardware
    (typically 46 bits = 64TB with current CPUs).

=============================================================================
"""

import os
import sys
import struct
import ctypes
import subprocess
import platform
import time
import mmap
from multiprocessing import Process


def demo_1_process_address_space():
    """
    Demo 1: Explore the current process's address space.

    On Linux:  reads /proc/self/maps
    On macOS:  uses vmmap via subprocess
    """
    print("=" * 70)
    print("DEMO 1: Process Address Space Layout")
    print("=" * 70)

    system = platform.system()

    if system == "Linux":
        print("\nReading /proc/self/maps:\n")
        try:
            with open("/proc/self/maps", "r") as f:
                lines = f.readlines()

            # Categorize regions
            categories = {
                "heap": [], "stack": [], "code": [],
                "lib": [], "vdso": [], "other": []
            }
            for line in lines:
                line = line.strip()
                if "[heap]" in line:
                    categories["heap"].append(line)
                elif "[stack]" in line:
                    categories["stack"].append(line)
                elif "[vdso]" in line or "[vvar]" in line:
                    categories["vdso"].append(line)
                elif "r-xp" in line and "/" in line:
                    categories["code"].append(line)
                elif ".so" in line:
                    categories["lib"].append(line)
                else:
                    categories["other"].append(line)

            for cat, entries in categories.items():
                if entries:
                    print(f"\n--- {cat.upper()} regions ---")
                    for e in entries[:3]:  # Show up to 3 per category
                        print(f"  {e}")
                    if len(entries) > 3:
                        print(f"  ... and {len(entries) - 3} more")

        except FileNotFoundError:
            print("  /proc/self/maps not available on this system.")

    elif system == "Darwin":
        print("\nUsing vmmap to inspect memory regions (summary):\n")
        pid = os.getpid()
        try:
            result = subprocess.run(
                ["vmmap", "-summary", str(pid)],
                capture_output=True, text=True, timeout=10
            )
            output = result.stdout + result.stderr
            # Print the summary table
            printing = False
            count = 0
            for line in output.split("\n"):
                if "REGION TYPE" in line or "MALLOC" in line or "Stack" in line:
                    printing = True
                if printing and count < 25:
                    print(f"  {line}")
                    count += 1
            if count == 0:
                print("  vmmap output (first 20 lines):")
                for line in output.split("\n")[:20]:
                    print(f"  {line}")
        except (FileNotFoundError, subprocess.TimeoutExpired):
            print("  vmmap not available. Falling back to ctypes inspection.")
            _show_address_info_ctypes()
    else:
        print(f"  Platform {system} not directly supported. Using ctypes.")
        _show_address_info_ctypes()

    print()


def _show_address_info_ctypes():
    """Helper: show address ranges using Python object introspection."""
    import types

    code_obj = _show_address_info_ctypes.__code__
    print(f"  Code object address:   {hex(id(code_obj))}")
    print(f"  Function address:      {hex(id(_show_address_info_ctypes))}")

    x = 42
    print(f"  Local var address:     {hex(id(x))}")

    heap_obj = [0] * 1000
    print(f"  Heap object address:   {hex(id(heap_obj))}")


def demo_2_virtual_address_illusion():
    """
    Demo 2: Show that two processes see the same virtual addresses for
    their local variables, proving virtual addresses are per-process.

    Each child allocates an array and prints its virtual address.
    Both will show similar virtual addresses despite being separate processes
    with completely separate physical memory.
    """
    print("=" * 70)
    print("DEMO 2: Virtual Address Illusion - Same Virtual, Different Physical")
    print("=" * 70)

    def child_work(name):
        """Each child prints the virtual address of its own local data."""
        data = bytearray(4096)  # allocate a page-sized buffer
        addr = id(data)
        # On CPython, id() returns the memory address of the object
        print(f"  Process {name} (PID {os.getpid()}): "
              f"data at virtual address {hex(addr)}")
        # Modify the data to prove it's independent
        data[0] = ord(name[0]) if isinstance(name, str) else 0
        time.sleep(0.1)

    print("\nSpawning two child processes that each allocate memory:\n")

    p1 = Process(target=child_work, args=("Alpha",))
    p2 = Process(target=child_work, args=("Bravo",))

    p1.start()
    p2.start()
    p1.join()
    p2.join()

    print("\n  KEY INSIGHT: Both processes may show similar (or even identical)")
    print("  virtual addresses, yet each has completely independent physical")
    print("  memory. The OS + MMU maintain separate page tables per process,")
    print("  so the same virtual address maps to different physical frames.")
    print()


def demo_3_address_decomposition():
    """
    Demo 3: Decompose a virtual address into page number and offset.

    Shows the bit-level breakdown for both 4KB and 2MB page sizes.
    """
    print("=" * 70)
    print("DEMO 3: Virtual Address Decomposition")
    print("=" * 70)

    # Use the address of a real Python object
    sample_data = bytearray(8192)
    vaddr = id(sample_data)

    print(f"\n  Virtual address of sample_data: {hex(vaddr)}")
    print(f"  Binary: {bin(vaddr)}")
    print()

    # --- 4KB pages (12-bit offset) ---
    page_offset_4k = vaddr & 0xFFF           # lower 12 bits
    page_number_4k = vaddr >> 12              # upper bits

    print("  With 4KB pages (offset = 12 bits):")
    print(f"    Page Number (VPN): {hex(page_number_4k)} ({page_number_4k})")
    print(f"    Page Offset:       {hex(page_offset_4k)} ({page_offset_4k})")
    print(f"    Verification:      {hex((page_number_4k << 12) | page_offset_4k)} "
          f"== {hex(vaddr)}")
    print()

    # --- 2MB pages (21-bit offset) ---
    page_offset_2m = vaddr & 0x1FFFFF        # lower 21 bits
    page_number_2m = vaddr >> 21              # upper bits

    print("  With 2MB huge pages (offset = 21 bits):")
    print(f"    Page Number (VPN): {hex(page_number_2m)} ({page_number_2m})")
    print(f"    Page Offset:       {hex(page_offset_2m)} ({page_offset_2m})")
    print(f"    Verification:      {hex((page_number_2m << 21) | page_offset_2m)} "
          f"== {hex(vaddr)}")
    print()

    # --- 1GB pages (30-bit offset) ---
    page_offset_1g = vaddr & 0x3FFFFFFF       # lower 30 bits
    page_number_1g = vaddr >> 30               # upper bits

    print("  With 1GB huge pages (offset = 30 bits):")
    print(f"    Page Number (VPN): {hex(page_number_1g)} ({page_number_1g})")
    print(f"    Page Offset:       {hex(page_offset_1g)} ({page_offset_1g})")
    print()

    # --- x86-64 full breakdown (48-bit virtual address) ---
    print("  x86-64 four-level breakdown of a 48-bit virtual address:")
    print("  (See Day 18 for full page table walk details)")
    # Mask to 48 bits
    va48 = vaddr & 0x0000FFFFFFFFFFFF
    offset = va48 & 0xFFF
    pt_idx = (va48 >> 12) & 0x1FF
    pd_idx = (va48 >> 21) & 0x1FF
    pdpt_idx = (va48 >> 30) & 0x1FF
    pml4_idx = (va48 >> 39) & 0x1FF

    print(f"    PML4  index [47:39]: {pml4_idx:>3d} ({hex(pml4_idx)})")
    print(f"    PDPT  index [38:30]: {pdpt_idx:>3d} ({hex(pdpt_idx)})")
    print(f"    PD    index [29:21]: {pd_idx:>3d} ({hex(pd_idx)})")
    print(f"    PT    index [20:12]: {pt_idx:>3d} ({hex(pt_idx)})")
    print(f"    Offset       [11:0]: {offset:>3d} ({hex(offset)})")
    print()


def demo_4_memory_regions():
    """
    Demo 4: Show different memory regions by examining addresses of
    various Python/C objects. Demonstrates code, heap, stack, and mmap.
    """
    print("=" * 70)
    print("DEMO 4: Memory Regions - Code, Heap, Stack, mmap")
    print("=" * 70)

    # Code segment: address of a function's bytecode
    code_addr = id(demo_4_memory_regions.__code__)

    # Heap: Python objects live on the heap
    heap_list = [0] * 10000
    heap_addr = id(heap_list)

    # Stack-ish: address of a local int (CPython stores small ints specially,
    # but large objects are heap-allocated; we use a frame object as proxy)
    frame = sys._getframe(0)
    frame_addr = id(frame)

    # mmap region
    mm = mmap.mmap(-1, 4096)  # anonymous mmap
    mm_addr = id(mm)

    # OS-level mmap: allocate anonymous memory via ctypes
    try:
        libc = ctypes.CDLL(None)
        # Use mmap(NULL, 4096, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANON, -1, 0)
        if platform.system() == "Darwin":
            MAP_ANON = 0x1000
        else:
            MAP_ANON = 0x20
        PROT_RW = 0x1 | 0x2  # PROT_READ | PROT_WRITE
        MAP_PRIVATE = 0x02

        libc.mmap.restype = ctypes.c_void_p
        libc.mmap.argtypes = [
            ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_long
        ]
        raw_mmap_addr = libc.mmap(
            None, 4096, PROT_RW, MAP_PRIVATE | MAP_ANON, -1, 0
        )
        has_raw_mmap = raw_mmap_addr and raw_mmap_addr != ctypes.c_void_p(-1).value
    except (OSError, AttributeError):
        raw_mmap_addr = None
        has_raw_mmap = False

    print("\n  Address map of different memory regions:\n")
    regions = [
        ("Code (bytecode)",    code_addr),
        ("Heap (list object)", heap_addr),
        ("Stack frame",        frame_addr),
        ("Python mmap object", mm_addr),
    ]
    if has_raw_mmap:
        regions.append(("Raw mmap (ctypes)", raw_mmap_addr))

    # Sort by address to show layout
    regions.sort(key=lambda x: x[1])

    for name, addr in regions:
        print(f"    {name:<25s} : {hex(addr)}")

    print("\n  Observations:")
    print("  - Code and heap typically occupy lower virtual addresses")
    print("  - Stack is at high virtual addresses (grows downward)")
    print("  - mmap regions are between heap and stack")
    print("  - The exact layout depends on ASLR (Address Space Layout Randomization)")

    mm.close()
    if has_raw_mmap:
        libc.munmap(ctypes.c_void_p(raw_mmap_addr), 4096)

    print()


def demo_5_overcommit():
    """
    Demo 5: Demonstrate memory overcommit.

    The OS allows allocating far more virtual memory than physical RAM.
    Pages are only backed by physical memory when actually written to
    (demand paging). This is why 'allocated' != 'used'.
    """
    print("=" * 70)
    print("DEMO 5: Memory Overcommit - Virtual != Physical")
    print("=" * 70)

    # Get approximate physical RAM
    system = platform.system()
    if system == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"],
                capture_output=True, text=True, timeout=5
            )
            phys_ram = int(result.stdout.strip())
        except (subprocess.TimeoutExpired, ValueError):
            phys_ram = 8 * 1024**3  # assume 8GB
    elif system == "Linux":
        try:
            with open("/proc/meminfo", "r") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        phys_ram = int(line.split()[1]) * 1024  # KB to bytes
                        break
                else:
                    phys_ram = 8 * 1024**3
        except FileNotFoundError:
            phys_ram = 8 * 1024**3
    else:
        phys_ram = 8 * 1024**3

    phys_ram_gb = phys_ram / (1024**3)
    print(f"\n  Physical RAM: {phys_ram_gb:.1f} GB")

    # Allocate large virtual mappings without touching the memory
    # mmap with MAP_PRIVATE|MAP_ANON reserves virtual address space
    # but doesn't actually use physical RAM until pages are written
    alloc_size = 1 * 1024**3  # 1GB per allocation
    num_allocs = 8
    total_virtual = alloc_size * num_allocs

    print(f"  Attempting to reserve {num_allocs} x 1GB = {num_allocs}GB virtual memory...")
    print(f"  (This may exceed physical RAM of {phys_ram_gb:.1f}GB -- that's the point!)\n")

    mappings = []
    for i in range(num_allocs):
        try:
            # mmap anonymous memory -- just reserves virtual address space
            mm = mmap.mmap(-1, alloc_size, access=mmap.ACCESS_WRITE)
            mappings.append(mm)
            print(f"    Allocation {i+1}: Reserved 1GB virtual memory "
                  f"(total: {(i+1)}GB) -- OK")
        except (OSError, mmap.error) as e:
            print(f"    Allocation {i+1}: Failed -- {e}")
            break

    print(f"\n  Successfully reserved {len(mappings)}GB of virtual memory")
    print(f"  Physical RAM is only {phys_ram_gb:.1f}GB")
    if len(mappings) * 1024**3 > phys_ram:
        print(f"  --> OVERCOMMIT: Virtual ({len(mappings)}GB) > Physical ({phys_ram_gb:.1f}GB)")
    print()

    # Now touch a small amount to show demand paging
    if mappings:
        print("  Touching first 4KB of each allocation (demand paging)...")
        for i, mm in enumerate(mappings):
            mm[0:4096] = b'\x42' * 4096  # Write one page
        print(f"  Only {len(mappings) * 4}KB of physical RAM actually used")
        print("  (plus page table overhead)")
        print()

    # Cleanup
    for mm in mappings:
        mm.close()

    print("  KEY INSIGHT: The OS separates allocation (virtual) from")
    print("  commitment (physical). This is 'overcommit'. Physical pages")
    print("  are assigned on first write (demand paging / minor page fault).")
    print("  In HFT: pre-fault all memory before trading starts to avoid")
    print("  page fault latency in the hot path.")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
#
# 1. Virtual memory provides ISOLATION (security), ABSTRACTION (simplicity),
#    and EFFICIENCY (overcommit + sharing) -- the trifecta that makes modern
#    OSes possible.
#
# 2. Every memory access goes through address translation:
#    Virtual Address -> MMU (TLB check -> page table walk) -> Physical Address
#
# 3. Address decomposition: lower bits = page offset, upper bits = page number.
#    For 4KB pages: 12-bit offset, remaining bits for VPN.
#
# 4. The OS can allocate more virtual memory than physical RAM (overcommit).
#    Physical pages are only assigned when memory is actually written to
#    (demand paging). In HFT, pre-touch all pages to avoid runtime faults.
#
# 5. ASLR randomizes virtual address layout for security. This means addresses
#    differ between runs, but the relative layout (code < heap < mmap < stack)
#    is preserved.
#
# 6. For HFT: understanding virtual memory is the foundation for TLB
#    optimization, huge page usage, NUMA awareness, and lock-free data
#    structure design. Every nanosecond of address translation overhead
#    matters at microsecond-scale latency targets.
# =============================================================================


if __name__ == "__main__":
    print()
    print("DAY 17: VIRTUAL MEMORY - ADDRESS SPACES AND ADDRESS TRANSLATION")
    print("=" * 70)
    print()

    demos = [
        ("1", "Process Address Space", demo_1_process_address_space),
        ("2", "Virtual Address Illusion", demo_2_virtual_address_illusion),
        ("3", "Address Decomposition", demo_3_address_decomposition),
        ("4", "Memory Regions", demo_4_memory_regions),
        ("5", "Overcommit", demo_5_overcommit),
    ]

    if len(sys.argv) > 1:
        choice = sys.argv[1]
        for num, name, func in demos:
            if choice == num:
                func()
                break
        else:
            print(f"Unknown demo: {choice}. Choose 1-5.")
    else:
        for num, name, func in demos:
            func()
            print("-" * 70)
            print()

    print("Day 17 complete. Next: Day 18 - Page Tables.")

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, "The Abstraction: Address Spaces" -- why each process sees a
#   private, contiguous linear space and how the OS sustains the illusion.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-intro.pdf
# - OSTEP, "Mechanism: Address Translation" -- base-and-bounds through to
#   paging, and the hardware/OS split that keeps translation cheap.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-mechanism.pdf
# - Ulrich Drepper, "What Every Programmer Should Know About Memory",
#   Part 4 (Virtual Memory) -- page-table trees and TLBs from the hardware
#   side.
#   https://www.akkadia.org/drepper/cpumemory.pdf
# =============================================================================
