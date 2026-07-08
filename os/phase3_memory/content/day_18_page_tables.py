#!/usr/bin/env python3
"""
Day 18: Page Tables - Multi-Level Translation Structures

=============================================================================
THEORY: PAGE TABLES AND ADDRESS TRANSLATION
=============================================================================

Page tables are the data structure the OS uses to map virtual addresses to
physical addresses. The MMU hardware traverses these tables on every TLB miss.

SINGLE-LEVEL PAGE TABLE -- WHY IT DOESN'T SCALE
-------------------------------------------------
A naive approach: one entry per virtual page.

For a 32-bit address space with 4KB pages:
  - Pages: 2^32 / 2^12 = 2^20 = 1,048,576 entries
  - Each PTE is 4 bytes -> 4MB per process
  - With 100 processes -> 400MB just for page tables
  - Barely manageable for 32-bit, but...

For a 48-bit address space (x86-64) with 4KB pages:
  - Pages: 2^48 / 2^12 = 2^36 = 68,719,476,736 entries
  - Each PTE is 8 bytes -> 512GB per process (!)
  - IMPOSSIBLE. Most of this space is unused.

MULTI-LEVEL PAGE TABLES -- THE SOLUTION
-----------------------------------------
Key insight: most of the virtual address space is UNUSED. A hierarchical
structure lets us skip entire subtrees of unmapped regions.

x86-64 uses a 4-LEVEL page table:

    48-bit Virtual Address decomposition:
    +--------+--------+--------+--------+------------+
    | PML4   | PDPT   | PD     | PT     | Offset     |
    | [47:39]| [38:30]| [29:21]| [20:12]| [11:0]     |
    | 9 bits | 9 bits | 9 bits | 9 bits | 12 bits    |
    +--------+--------+--------+--------+------------+
    |  512   |  512   |  512   |  512   |   4096     |
    | entries| entries| entries| entries|   bytes    |

PAGE TABLE WALK (4-level):

    CR3 Register (per process)
    contains physical addr of PML4 table
         |
         v
    +----------+      +----------+      +----------+      +----------+
    | PML4     |      | PDPT     |      | PD       |      | PT       |
    | Table    | ---> | Table    | ---> | Table    | ---> | Table    |
    | 512      |      | 512      |      | 512      |      | 512      |
    | entries  |      | entries  |      | entries  |      | entries  |
    +----------+      +----------+      +----------+      +----------+
    index=VA[47:39]   index=VA[38:30]   index=VA[29:21]   index=VA[20:12]
         |                 |                 |                 |
         v                 v                 v                 v
    Get phys addr     Get phys addr     Get phys addr     Get phys addr
    of PDPT table     of PD table       of PT table       of 4KB page
                                                               |
                                                               v
                                                    Physical Page Frame
                                                    + offset VA[11:0]
                                                    = PHYSICAL ADDRESS

    Each step is a MEMORY ACCESS. 4 levels = 4 memory reads just to
    translate one address. This is why the TLB is so critical.

PAGE TABLE ENTRY (PTE) FORMAT (x86-64):
-----------------------------------------

    Bit(s)  | Name         | Meaning
    --------|--------------|-----------------------------------------------
    0       | Present (P)  | 1 = page is in physical memory
    1       | Read/Write   | 0 = read-only, 1 = read+write
    2       | User/Super   | 0 = kernel only, 1 = user accessible
    3       | PWT          | Page-level Write-Through
    4       | PCD          | Page-level Cache Disable
    5       | Accessed (A) | Set by hardware on any access
    6       | Dirty (D)    | Set by hardware on write (PT level only)
    7       | PS/PAT       | Page Size (1=large page) / PAT bit
    8       | Global (G)   | Don't flush from TLB on CR3 change
    11:9    | Available    | OS can use these bits
    12:51   | Phys Addr    | Physical frame address (bits 12-51)
    62:52   | Available    | OS can use these bits
    63      | NX (XD)      | No-Execute: 1 = cannot execute code here

HUGE PAGES (2MB, 1GB):
-----------------------
- 2MB pages: PD entry has PS=1, skips PT level -> 3 memory accesses
  - Offset is 21 bits (bits [20:0])
- 1GB pages: PDPT entry has PS=1, skips PD and PT -> 2 memory accesses
  - Offset is 30 bits (bits [29:0])
- HFT systems use 2MB/1GB huge pages to reduce TLB misses

COST ANALYSIS:
--------------
- TLB hit:   ~1 cycle (< 1ns at 3GHz)
- TLB miss:  4 memory accesses for page walk
  - Best case (all page table pages in cache): ~20ns
  - Worst case (cache misses on page walk): ~100ns+
- Page fault: ~1ms (disk I/O) or ~1us (minor fault, no disk)

=============================================================================
INTERVIEW Q&A
=============================================================================

Q1: "How does a 4-level page table translate a virtual address?"
A1: The CR3 register points to the PML4 table base (physical address). We
    extract bits [47:39] (9 bits) as the PML4 index, read that entry to get
    the physical address of the PDPT table. Then bits [38:30] index into PDPT
    to find the PD table, bits [29:21] index into PD to find the PT table,
    and bits [20:12] index into PT to get the physical page frame address.
    Finally, bits [11:0] give the offset within the page. Total: 4 memory
    accesses plus the final data access. Each table has 512 entries (2^9)
    and fits in exactly one 4KB page (512 * 8 bytes = 4096).

Q2: "Why do we use multi-level page tables instead of a flat table?"
A2: A flat table for 48-bit addresses would need 2^36 entries = 512GB per
    process, which is absurd. Multi-level tables exploit the fact that most
    of the address space is unused. If a PML4 entry is "not present," we
    skip an entire 512GB region without allocating any sub-tables. A typical
    process might only need ~10-50 page table pages vs the 512GB a flat
    table would require. The trade-off is slower translation (4 memory reads
    vs 1), but the TLB absorbs this cost for frequently accessed pages.

Q3: "What bits are in a page table entry?"
A3: Key bits: Present (is the page in RAM?), Read/Write (writable?),
    User/Supervisor (accessible from userspace?), Accessed (has it been
    read?), Dirty (has it been written?), NX/XD (can code execute here?).
    The OS uses Accessed/Dirty bits for page replacement algorithms. NX
    prevents code execution on data pages (security: DEP/W^X). The physical
    frame address occupies bits [12:51]. Several bits are reserved for OS
    use (e.g., marking pages as copy-on-write, swapped out, etc.).

=============================================================================
"""

import os
import sys
import struct
import random


# Page/table size constants
PAGE_SIZE_4K = 4096
PAGE_SIZE_2M = 2 * 1024 * 1024
PAGE_SIZE_1G = 1024 * 1024 * 1024
PTE_SIZE = 8  # bytes per page table entry
ENTRIES_PER_TABLE = 512  # 2^9 entries per table level


def demo_1_single_level_page_table():
    """
    Demo 1: Simulate a single-level page table using a dictionary.

    Shows the basic concept: VPN -> PFN mapping.
    Illustrates why flat page tables are too large for modern address spaces.
    """
    print("=" * 70)
    print("DEMO 1: Single-Level Page Table Simulation")
    print("=" * 70)

    # Simulate a small address space: 16-bit addresses, 256-byte pages
    ADDR_BITS = 16          # 64KB address space
    PAGE_BITS = 8           # 256-byte pages
    OFFSET_BITS = PAGE_BITS
    NUM_PAGES = 2 ** (ADDR_BITS - OFFSET_BITS)  # 256 pages

    print(f"\n  Simulated system:")
    print(f"    Address space: {ADDR_BITS} bits = {2**ADDR_BITS} bytes")
    print(f"    Page size:     {2**PAGE_BITS} bytes")
    print(f"    Total pages:   {NUM_PAGES}")
    print(f"    Page table:    {NUM_PAGES} entries")
    print()

    # Page table: VPN -> (present, PFN)
    # Only map a few pages to show sparsity
    page_table = {}
    mapped_pages = {
        0x00: 0x05,   # VPN 0 -> PFN 5
        0x01: 0x10,   # VPN 1 -> PFN 16
        0x10: 0x03,   # VPN 16 -> PFN 3
        0x42: 0x20,   # VPN 66 -> PFN 32
        0xFF: 0x01,   # VPN 255 -> PFN 1
    }

    for vpn, pfn in mapped_pages.items():
        page_table[vpn] = {"present": True, "pfn": pfn, "rw": True, "dirty": False}

    print(f"  Mapped {len(mapped_pages)} of {NUM_PAGES} pages "
          f"({len(mapped_pages)/NUM_PAGES*100:.1f}% utilized)")
    print()

    # Translate some virtual addresses
    test_addresses = [0x0042, 0x0100, 0x1080, 0x4201, 0x3000]

    print("  Address Translation:")
    print(f"  {'Virtual Addr':<15s} {'VPN':<8s} {'Offset':<8s} {'PFN':<8s} {'Physical':<15s} {'Status'}")
    print("  " + "-" * 65)

    for vaddr in test_addresses:
        vpn = (vaddr >> OFFSET_BITS) & 0xFF
        offset = vaddr & 0xFF

        if vpn in page_table and page_table[vpn]["present"]:
            pfn = page_table[vpn]["pfn"]
            paddr = (pfn << OFFSET_BITS) | offset
            status = "OK"
            paddr_str = hex(paddr)
        else:
            pfn = "-"
            paddr_str = "PAGE FAULT"
            status = "FAULT"

        print(f"  {hex(vaddr):<15s} {hex(vpn):<8s} {hex(offset):<8s} "
              f"{str(pfn):<8s} {paddr_str:<15s} {status}")

    print()

    # Show why flat tables don't scale
    print("  Why flat page tables fail at scale:")
    for bits, name in [(32, "32-bit"), (48, "x86-64 48-bit"), (57, "LA57 57-bit")]:
        num_entries = 2 ** (bits - 12)  # 4KB pages
        table_size = num_entries * PTE_SIZE
        if table_size >= 1024**3:
            size_str = f"{table_size / 1024**3:.0f} GB"
        elif table_size >= 1024**2:
            size_str = f"{table_size / 1024**2:.0f} MB"
        else:
            size_str = f"{table_size / 1024:.0f} KB"
        print(f"    {name:<20s}: {num_entries:>15,} entries = {size_str} per process")

    print()


def demo_2_multilevel_page_walk():
    """
    Demo 2: Simulate a full x86-64 4-level page table walk.

    Builds a minimal 4-level page table structure in Python dictionaries
    and walks it to translate a virtual address.
    """
    print("=" * 70)
    print("DEMO 2: 4-Level Page Table Walk Simulation (x86-64)")
    print("=" * 70)

    # Simulate physical memory as a dictionary of page-sized frames
    # Each "frame" is a dict acting as a 512-entry table
    physical_memory = {}
    next_free_frame = 0x1000  # Start allocating frames here

    def alloc_frame():
        nonlocal next_free_frame
        frame = next_free_frame
        next_free_frame += PAGE_SIZE_4K
        physical_memory[frame] = {}  # Empty table
        return frame

    # Build page table hierarchy for a mapping:
    # Virtual  0x00007FFF12345678  ->  Physical frame 0xABCDE000
    target_vaddr = 0x00007FFF12345678
    target_pfn = 0xABCDE000

    # Decompose virtual address
    offset    = target_vaddr & 0xFFF
    pt_idx    = (target_vaddr >> 12) & 0x1FF
    pd_idx    = (target_vaddr >> 21) & 0x1FF
    pdpt_idx  = (target_vaddr >> 30) & 0x1FF
    pml4_idx  = (target_vaddr >> 39) & 0x1FF

    print(f"\n  Target mapping: VA {hex(target_vaddr)} -> PA {hex(target_pfn | offset)}")
    print(f"\n  Address decomposition:")
    print(f"    PML4  index [47:39]: {pml4_idx} (0x{pml4_idx:03x})")
    print(f"    PDPT  index [38:30]: {pdpt_idx} (0x{pdpt_idx:03x})")
    print(f"    PD    index [29:21]: {pd_idx} (0x{pd_idx:03x})")
    print(f"    PT    index [20:12]: {pt_idx} (0x{pt_idx:03x})")
    print(f"    Offset       [11:0]: {offset} (0x{offset:03x})")
    print()

    # Build the 4-level structure
    pml4_frame = alloc_frame()
    pdpt_frame = alloc_frame()
    pd_frame   = alloc_frame()
    pt_frame   = alloc_frame()

    # Wire up: PML4[idx] -> PDPT
    physical_memory[pml4_frame][pml4_idx] = {
        "present": True, "frame": pdpt_frame, "rw": True, "user": True
    }
    # PDPT[idx] -> PD
    physical_memory[pdpt_frame][pdpt_idx] = {
        "present": True, "frame": pd_frame, "rw": True, "user": True
    }
    # PD[idx] -> PT
    physical_memory[pd_frame][pd_idx] = {
        "present": True, "frame": pt_frame, "rw": True, "user": True
    }
    # PT[idx] -> physical page
    physical_memory[pt_frame][pt_idx] = {
        "present": True, "frame": target_pfn, "rw": True, "user": True,
        "dirty": False, "accessed": False, "nx": False
    }

    # Now walk the page table
    cr3 = pml4_frame  # CR3 register points to PML4

    print("  PAGE TABLE WALK:")
    print("  " + "-" * 60)

    # Step 1: Read PML4
    print(f"  Step 1: CR3 = {hex(cr3)} -> PML4 table")
    pml4_entry = physical_memory[cr3].get(pml4_idx)
    if not pml4_entry or not pml4_entry["present"]:
        print("    PAGE FAULT: PML4 entry not present")
        return
    print(f"    PML4[{pml4_idx}] -> PDPT at {hex(pml4_entry['frame'])}")

    # Step 2: Read PDPT
    pdpt_base = pml4_entry["frame"]
    print(f"  Step 2: Read PDPT at {hex(pdpt_base)}")
    pdpt_entry = physical_memory[pdpt_base].get(pdpt_idx)
    if not pdpt_entry or not pdpt_entry["present"]:
        print("    PAGE FAULT: PDPT entry not present")
        return
    print(f"    PDPT[{pdpt_idx}] -> PD at {hex(pdpt_entry['frame'])}")

    # Step 3: Read PD
    pd_base = pdpt_entry["frame"]
    print(f"  Step 3: Read PD at {hex(pd_base)}")
    pd_entry = physical_memory[pd_base].get(pd_idx)
    if not pd_entry or not pd_entry["present"]:
        print("    PAGE FAULT: PD entry not present")
        return
    print(f"    PD[{pd_idx}] -> PT at {hex(pd_entry['frame'])}")

    # Step 4: Read PT
    pt_base = pd_entry["frame"]
    print(f"  Step 4: Read PT at {hex(pt_base)}")
    pt_entry = physical_memory[pt_base].get(pt_idx)
    if not pt_entry or not pt_entry["present"]:
        print("    PAGE FAULT: PT entry not present")
        return
    print(f"    PT[{pt_idx}] -> Page frame at {hex(pt_entry['frame'])}")

    # Final: Combine frame + offset
    phys_addr = pt_entry["frame"] | offset
    print(f"\n  RESULT: Physical address = {hex(pt_entry['frame'])} + {hex(offset)} = {hex(phys_addr)}")
    print(f"  Memory accesses for this walk: 4 (+ 1 for the actual data)")
    print(f"  Page table pages allocated: {len(physical_memory)} (4 tables x 4KB = 16KB)")
    print()


def demo_3_address_translation_calculator():
    """
    Demo 3: Interactive address translation calculator.

    Takes any 48-bit virtual address and decomposes it into the full
    x86-64 4-level page table indices.
    """
    print("=" * 70)
    print("DEMO 3: x86-64 Address Translation Calculator")
    print("=" * 70)

    test_addresses = [
        0x00007FFF12345678,
        0x0000000000400000,  # Typical text segment start
        0x00007FFFFFFF0000,  # Near top of user space (stack area)
        0x0000555555554000,  # PIE executable base (common with ASLR)
        0x00007F0000000000,  # mmap region
    ]

    print(f"\n  {'Virtual Address':<22s} | {'PML4':>5s} | {'PDPT':>5s} | "
          f"{'PD':>5s} | {'PT':>5s} | {'Offset':>6s}")
    print("  " + "-" * 68)

    for vaddr in test_addresses:
        # Mask to 48 bits (sign-extend check)
        va = vaddr & 0x0000FFFFFFFFFFFF

        offset    = va & 0xFFF
        pt_idx    = (va >> 12) & 0x1FF
        pd_idx    = (va >> 21) & 0x1FF
        pdpt_idx  = (va >> 30) & 0x1FF
        pml4_idx  = (va >> 39) & 0x1FF

        print(f"  {hex(vaddr):<22s} | {pml4_idx:>5d} | {pdpt_idx:>5d} | "
              f"{pd_idx:>5d} | {pt_idx:>5d} | {offset:>6d}")

    print()

    # Show the binary breakdown for one address in detail
    vaddr = 0x00007FFF12345678
    va = vaddr & 0x0000FFFFFFFFFFFF
    bits = format(va, '048b')

    print(f"  Detailed binary breakdown of {hex(vaddr)}:")
    print()
    print(f"  Bits [47:39] PML4:   {bits[0:9]}  = {int(bits[0:9], 2):>3d}")
    print(f"  Bits [38:30] PDPT:   {bits[9:18]}  = {int(bits[9:18], 2):>3d}")
    print(f"  Bits [29:21] PD:     {bits[18:27]}  = {int(bits[18:27], 2):>3d}")
    print(f"  Bits [20:12] PT:     {bits[27:36]}  = {int(bits[27:36], 2):>3d}")
    print(f"  Bits [11:0]  Offset: {bits[36:48]} = {int(bits[36:48], 2):>4d}")
    print()

    # Reconstruct
    pml4_idx  = int(bits[0:9], 2)
    pdpt_idx  = int(bits[9:18], 2)
    pd_idx    = int(bits[18:27], 2)
    pt_idx    = int(bits[27:36], 2)
    offset    = int(bits[36:48], 2)
    reconstructed = (pml4_idx << 39) | (pdpt_idx << 30) | (pd_idx << 21) | (pt_idx << 12) | offset
    print(f"  Reconstructed: {hex(reconstructed)} == {hex(va)} -> {'MATCH' if reconstructed == va else 'MISMATCH'}")
    print()


def demo_4_pte_bit_manipulation():
    """
    Demo 4: Page Table Entry bit manipulation.

    Demonstrates encoding/decoding x86-64 PTE format with all standard flags.
    """
    print("=" * 70)
    print("DEMO 4: Page Table Entry (PTE) Bit Fields")
    print("=" * 70)

    # PTE bit positions
    PTE_PRESENT    = 1 << 0
    PTE_RW         = 1 << 1
    PTE_USER       = 1 << 2
    PTE_PWT        = 1 << 3
    PTE_PCD        = 1 << 4
    PTE_ACCESSED   = 1 << 5
    PTE_DIRTY      = 1 << 6
    PTE_PS         = 1 << 7   # Page Size (for PD/PDPT entries)
    PTE_GLOBAL     = 1 << 8
    PTE_NX         = 1 << 63  # No-Execute

    ADDR_MASK = 0x000FFFFFFFFFF000  # Bits [51:12] for physical address

    def encode_pte(phys_frame, present=True, rw=False, user=False,
                   accessed=False, dirty=False, nx=False, global_=False):
        """Encode a PTE from components."""
        pte = phys_frame & ADDR_MASK
        if present:  pte |= PTE_PRESENT
        if rw:       pte |= PTE_RW
        if user:     pte |= PTE_USER
        if accessed: pte |= PTE_ACCESSED
        if dirty:    pte |= PTE_DIRTY
        if nx:       pte |= PTE_NX
        if global_:  pte |= PTE_GLOBAL
        return pte

    def decode_pte(pte):
        """Decode a PTE into its components."""
        return {
            "phys_frame": hex(pte & ADDR_MASK),
            "present":    bool(pte & PTE_PRESENT),
            "rw":         bool(pte & PTE_RW),
            "user":       bool(pte & PTE_USER),
            "pwt":        bool(pte & PTE_PWT),
            "pcd":        bool(pte & PTE_PCD),
            "accessed":   bool(pte & PTE_ACCESSED),
            "dirty":      bool(pte & PTE_DIRTY),
            "ps":         bool(pte & PTE_PS),
            "global":     bool(pte & PTE_GLOBAL),
            "nx":         bool(pte & PTE_NX),
        }

    def print_pte(label, pte):
        info = decode_pte(pte)
        flags = []
        if info["present"]:  flags.append("P")
        if info["rw"]:       flags.append("RW")
        if info["user"]:     flags.append("U")
        if info["accessed"]: flags.append("A")
        if info["dirty"]:    flags.append("D")
        if info["global"]:   flags.append("G")
        if info["nx"]:       flags.append("NX")
        if info["ps"]:       flags.append("PS")
        flag_str = "|".join(flags) if flags else "NONE"
        print(f"    {label}")
        print(f"      Raw: 0x{pte:016x}")
        print(f"      Frame: {info['phys_frame']}  Flags: [{flag_str}]")

    print("\n  Encoding and decoding x86-64 Page Table Entries:\n")

    # Example 1: Code page (read-only, executable, user accessible)
    pte_code = encode_pte(0x0000000ABCDE0000, present=True, rw=False,
                          user=True, accessed=True, nx=False)
    print_pte("Code page (read-only, executable):", pte_code)

    # Example 2: Data page (read-write, no-execute, dirty)
    pte_data = encode_pte(0x0000000012340000, present=True, rw=True,
                          user=True, accessed=True, dirty=True, nx=True)
    print_pte("Data page (RW, no-execute, dirty):", pte_data)

    # Example 3: Kernel page (supervisor only)
    pte_kernel = encode_pte(0x0000000000100000, present=True, rw=True,
                            user=False, global_=True)
    print_pte("Kernel page (supervisor, global):", pte_kernel)

    # Example 4: Swapped-out page (not present, OS stores swap location)
    pte_swap = 0x0000DEAD00000000  # Not present, OS uses bits for swap info
    print_pte("Swapped page (not present):", pte_swap)

    print()

    # Demonstrate bit manipulation operations
    print("  Common PTE operations:\n")

    pte = pte_data
    print(f"    Original:           0x{pte:016x}")
    print(f"    Is present?         {bool(pte & PTE_PRESENT)}")
    print(f"    Is writable?        {bool(pte & PTE_RW)}")
    print(f"    Is dirty?           {bool(pte & PTE_DIRTY)}")

    # Clear dirty bit (OS does this after writing page to disk)
    pte_clean = pte & ~PTE_DIRTY
    print(f"    After clear dirty:  0x{pte_clean:016x}  dirty={bool(pte_clean & PTE_DIRTY)}")

    # Make read-only (for copy-on-write)
    pte_cow = pte & ~PTE_RW
    print(f"    After make R/O:     0x{pte_cow:016x}  rw={bool(pte_cow & PTE_RW)}")

    # Mark not present (for swapout)
    pte_evict = pte & ~PTE_PRESENT
    print(f"    After evict:        0x{pte_evict:016x}  present={bool(pte_evict & PTE_PRESENT)}")

    # Extract physical frame
    frame = (pte & ADDR_MASK) >> 12
    print(f"    Physical frame #:   {frame} (0x{frame:x})")

    print()


def demo_5_page_table_overhead():
    """
    Demo 5: Calculate page table memory overhead for various scenarios.

    Shows how multi-level page tables save memory compared to flat tables,
    and how the overhead changes with different memory footprints.
    """
    print("=" * 70)
    print("DEMO 5: Page Table Memory Overhead Analysis")
    print("=" * 70)

    TABLE_SIZE = 4096  # Each page table page is 4KB
    ENTRIES = 512       # 512 entries per table page

    def calc_overhead_flat(vaddr_bits, page_size_bits):
        """Memory needed for a flat (single-level) page table."""
        num_pages = 2 ** (vaddr_bits - page_size_bits)
        return num_pages * PTE_SIZE

    def calc_overhead_multilevel(mapped_pages):
        """
        Estimate multi-level page table overhead for x86-64.

        Given a set of mapped virtual pages, calculate how many table pages
        are needed at each level.
        """
        pml4_indices = set()
        pdpt_indices = set()
        pd_indices = set()
        pt_indices = set()

        for vpage in mapped_pages:
            pt_idx    = vpage & 0x1FF
            pd_idx    = (vpage >> 9) & 0x1FF
            pdpt_idx  = (vpage >> 18) & 0x1FF
            pml4_idx  = (vpage >> 27) & 0x1FF

            pml4_indices.add(pml4_idx)
            pdpt_indices.add((pml4_idx, pdpt_idx))
            pd_indices.add((pml4_idx, pdpt_idx, pd_idx))
            pt_indices.add((pml4_idx, pdpt_idx, pd_idx, pt_idx))

        # Count unique table pages needed
        num_pml4 = 1  # Always one PML4 table
        num_pdpt = len(pml4_indices)    # One PDPT per used PML4 entry
        num_pd   = len(pdpt_indices)    # One PD per used PDPT entry
        num_pt   = len(pd_indices)      # One PT per used PD entry

        total_tables = num_pml4 + num_pdpt + num_pd + num_pt
        total_bytes = total_tables * TABLE_SIZE

        return {
            "pml4": num_pml4, "pdpt": num_pdpt, "pd": num_pd, "pt": num_pt,
            "total_tables": total_tables, "total_bytes": total_bytes
        }

    # Scenario analysis
    print("\n  Part A: Flat vs Multi-Level for different address spaces:\n")
    print(f"  {'Config':<25s} {'Flat Table Size':>18s}")
    print("  " + "-" * 45)
    for bits, name in [(32, "32-bit / 4KB page"),
                       (48, "48-bit / 4KB page"),
                       (48, "48-bit / 2MB page"),
                       (57, "57-bit / 4KB page (LA57)")]:
        page_bits = 21 if "2MB" in name else 12
        size = calc_overhead_flat(bits, page_bits)
        if size >= 1024**4:
            s = f"{size/1024**4:.0f} TB"
        elif size >= 1024**3:
            s = f"{size/1024**3:.0f} GB"
        elif size >= 1024**2:
            s = f"{size/1024**2:.0f} MB"
        else:
            s = f"{size/1024:.0f} KB"
        print(f"  {name:<25s} {s:>18s}")

    # Scenario B: Real-world process scenarios
    print(f"\n  Part B: Multi-level overhead for typical processes:\n")

    scenarios = [
        ("Tiny (1MB mapped)", 256),              # 256 x 4KB = 1MB
        ("Small (16MB mapped)", 4096),            # 4096 x 4KB = 16MB
        ("Medium (256MB mapped)", 65536),         # 65536 x 4KB = 256MB
        ("Large (2GB mapped)", 524288),           # 524288 x 4KB = 2GB
        ("HFT (4GB contiguous)", 1048576),        # 1M x 4KB = 4GB
    ]

    print(f"  {'Scenario':<25s} {'Pages':>10s} {'PML4':>6s} {'PDPT':>6s} "
          f"{'PD':>6s} {'PT':>8s} {'Overhead':>12s} {'Ratio':>8s}")
    print("  " + "-" * 88)

    for name, num_pages in scenarios:
        # Generate contiguous page numbers (typical for mapped memory)
        # Start at a realistic virtual address region
        start_vpage = 0x7FFF00000  # somewhere in user space
        mapped = set(range(start_vpage, start_vpage + num_pages))

        overhead = calc_overhead_multilevel(mapped)
        mapped_bytes = num_pages * PAGE_SIZE_4K
        ratio = overhead["total_bytes"] / mapped_bytes * 100

        if overhead["total_bytes"] >= 1024**2:
            size_str = f"{overhead['total_bytes']/1024**2:.1f} MB"
        else:
            size_str = f"{overhead['total_bytes']/1024:.0f} KB"

        print(f"  {name:<25s} {num_pages:>10,d} {overhead['pml4']:>6d} "
              f"{overhead['pdpt']:>6d} {overhead['pd']:>6d} {overhead['pt']:>8d} "
              f"{size_str:>12s} {ratio:>7.2f}%")

    print()

    # Scenario C: Scattered vs contiguous mappings
    print("  Part C: Scattered vs Contiguous (same number of pages):\n")

    num_pages = 1024  # 4MB of data

    # Contiguous: all pages in a row
    contig = set(range(0x7FFF00000, 0x7FFF00000 + num_pages))
    oh_contig = calc_overhead_multilevel(contig)

    # Scattered: one page in each PD region (spread across 2MB regions)
    scattered = set()
    for i in range(num_pages):
        # Each page in a different PD entry region (512 pages apart)
        scattered.add(0x7FFF00000 + i * 512)
    oh_scatter = calc_overhead_multilevel(scattered)

    print(f"    Contiguous {num_pages} pages: "
          f"{oh_contig['total_tables']} table pages = "
          f"{oh_contig['total_bytes']/1024:.0f} KB overhead")
    print(f"    Scattered  {num_pages} pages: "
          f"{oh_scatter['total_tables']} table pages = "
          f"{oh_scatter['total_bytes']/1024:.0f} KB overhead")
    print(f"    Scattered uses {oh_scatter['total_bytes']/oh_contig['total_bytes']:.1f}x "
          f"more page table memory!")
    print()
    print("  INSIGHT: Contiguous virtual allocations need far fewer page table")
    print("  pages. This is yet another reason HFT systems prefer huge pages")
    print("  and contiguous allocations.")
    print()


# =============================================================================
# KEY TAKEAWAYS
# =============================================================================
#
# 1. x86-64 uses 4-level page tables: PML4 -> PDPT -> PD -> PT -> Page.
#    Each level has 512 entries (9 bits), fitting perfectly in one 4KB page.
#    A page table walk requires 4 sequential memory reads.
#
# 2. Multi-level page tables save memory by not allocating sub-tables for
#    unused regions. A process using 256MB needs ~260KB of page tables, not
#    the 512GB a flat table would require.
#
# 3. PTEs contain Present, R/W, User, Accessed, Dirty, and NX bits. The OS
#    uses these for access control, page replacement (clock/LRU via Accessed),
#    write-back optimization (Dirty), and security (NX prevents code injection).
#
# 4. Huge pages (2MB, 1GB) short-circuit the walk: a 2MB page stops at the
#    PD level (3 accesses), a 1GB page stops at PDPT (2 accesses). Fewer
#    levels = faster walks = fewer TLB entries needed.
#
# 5. For HFT: page table walks are the hidden cost behind TLB misses. Each
#    miss costs 4 memory accesses (~20-100ns). Use huge pages, keep working
#    sets contiguous, and pre-fault all memory before trading starts.
# =============================================================================


if __name__ == "__main__":
    print()
    print("DAY 18: PAGE TABLES - MULTI-LEVEL TRANSLATION STRUCTURES")
    print("=" * 70)
    print()

    demos = [
        ("1", "Single-Level Page Table", demo_1_single_level_page_table),
        ("2", "4-Level Page Table Walk", demo_2_multilevel_page_walk),
        ("3", "Address Translation Calculator", demo_3_address_translation_calculator),
        ("4", "PTE Bit Manipulation", demo_4_pte_bit_manipulation),
        ("5", "Page Table Overhead", demo_5_page_table_overhead),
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

    print("Day 18 complete. Next: Day 19 - TLB (Translation Lookaside Buffer).")

# =============================================================================
# FURTHER READING
# =============================================================================
# - OSTEP, "Paging: Introduction" -- the page-table data structure and the
#   basic linear virtual-to-physical translation.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-paging.pdf
# - OSTEP, "Paging: Smaller Tables" -- why single-level tables waste memory
#   and how multi-level (tree) page tables fix it.
#   https://pages.cs.wisc.edu/~remzi/OSTEP/vm-smalltables.pdf
# - LWN, "Five-level page tables" -- the real x86-64 multi-level walk and
#   why an extra level was added.
#   https://lwn.net/Articles/717293/
# =============================================================================
