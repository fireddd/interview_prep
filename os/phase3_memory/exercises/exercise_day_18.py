"""
Exercise -- Day 18: Page Tables
=================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_18.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: Why are multi-level page tables more space-efficient than a single
    flat page table?
    A) They use smaller page sizes to reduce fragmentation
    B) Only subtrees covering mapped pages need to be allocated;
       sparse address spaces waste far less memory
    C) They compress page table entries using run-length encoding
    D) They store entries in the TLB instead of RAM

Q2: On x86-64 with 4-level paging (no TLB), how many memory accesses
    are needed to translate one virtual address to a physical address
    (counting both the page walk and the final data access)?
    A) 2 (one for the page table, one for data)
    B) 3
    C) 4
    D) 5 (four levels of page table + one data access)

Q3: How is a 48-bit x86-64 virtual address divided for 4-level paging
    with 4 KB pages?
    A) 12-12-12-12 (four 12-bit indices)
    B) 9-9-9-9-12 (four 9-bit indices + 12-bit offset)
    C) 10-10-10-10-8 (four 10-bit indices + 8-bit offset)
    D) 16-16-16 (three 16-bit indices)

Q4: Which PTE flag, when cleared, causes ANY access to the page to
    fault -- regardless of read/write/execute?
    A) R/W (read/write bit)
    B) U/S (user/supervisor bit)
    C) P (present bit)
    D) D (dirty bit)

Q5: A process uses 1 GB of virtual memory (contiguous from address 0).
    With 4 KB pages and 8-byte PTEs, how much memory do the leaf-level
    page table entries alone consume?
    A) 256 KB
    B) 2 MB
    C) 8 MB
    D) 1 GB

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  A flat page table for 48-bit addresses with 4 KB pages would need
        2^36 entries (~64 billion). Multi-level tables only allocate tables
        for virtual ranges that are actually mapped, typically saving >99%.

Q2 = D  CR3 -> PML4 entry (1) -> PDPT entry (2) -> PD entry (3) ->
        PT entry (4) -> final data access (5). Five total memory accesses.

Q3 = B  Bits [47:39] = PML4 index (9 bits), [38:30] = PDPT (9 bits),
        [29:21] = PD (9 bits), [20:12] = PT (9 bits), [11:0] = offset
        (12 bits). Each 9-bit index selects among 512 entries in a
        4 KB table (512 * 8 bytes = 4096).

Q4 = C  The Present bit. If P=0, the MMU immediately faults regardless
        of the access type. The OS can then handle demand paging, swap-in,
        or deliver SIGSEGV. R/W and NX control specific access types.

Q5 = B  1 GB / 4 KB = 2^18 = 262,144 pages. Each PTE is 8 bytes.
        262,144 * 8 = 2,097,152 bytes = 2 MB. This is just the leaf
        level; upper levels add ~4 KB each.
"""

import os
import sys
import math
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: Two-Level Page Table Simulator
# =============================================================================
def exercise_1():
    """
    TODO: Implement a 2-level page table simulator.

    Configuration:
        - 32-bit virtual address space
        - 4 KB page size (12-bit offset)
        - 10-bit first-level index, 10-bit second-level index
        - Each PTE stores: frame_number and a present bit

    Implement:
        - insert(virtual_page_number, physical_frame_number)
          Allocate second-level tables on demand.
        - lookup(virtual_page_number) -> physical_frame_number or None
        - translate(virtual_address) -> physical_address or raises PageFault

    Test by inserting several mappings, looking them up, and translating
    full virtual addresses.

    Return the page table object or data structure.
    """
    pass


# =============================================================================
# EXERCISE 2: Parse x86-64 Virtual Address
# =============================================================================
def exercise_2(virtual_address):
    """
    TODO: Parse a 48-bit x86-64 virtual address into its components
    for 4-level paging with 4 KB pages.

    Extract:
        - pml4_index:  bits [47:39]  (9 bits)
        - pdpt_index:  bits [38:30]  (9 bits)
        - pd_index:    bits [29:21]  (9 bits)
        - pt_index:    bits [20:12]  (9 bits)
        - offset:      bits [11:0]   (12 bits)

    Return a dict with these five fields.

    Test addresses:
        0x00007FFE12345678
        0x0000000000401000
        0xFFFF800000000000
    """
    pass


# =============================================================================
# EXERCISE 3: PTE Bit Manipulation
# =============================================================================
def exercise_3():
    """
    TODO: Implement a PTE (Page Table Entry) class that packs/unpacks
    the following fields into a 64-bit integer using bit manipulation:

    Bit layout (simplified x86-64):
        Bit 0:      Present (P)
        Bit 1:      Read/Write (R/W) -- 0=read-only, 1=read-write
        Bit 2:      User/Supervisor (U/S) -- 0=kernel-only, 1=user-accessible
        Bit 5:      Accessed (A)
        Bit 6:      Dirty (D)
        Bits 12-51: Physical frame number (40 bits)
        Bit 63:     No-Execute (NX)

    Implement:
        - from_frame(frame_number, present, rw, user, nx) -> int (PTE)
        - is_present(pte) -> bool
        - is_writable(pte) -> bool
        - is_user(pte) -> bool
        - is_dirty(pte) -> bool
        - is_nx(pte) -> bool
        - get_frame(pte) -> int
        - set_dirty(pte) -> int (returns new PTE with dirty bit set)
        - set_accessed(pte) -> int

    Return a list of test results demonstrating each function.
    """
    pass


# =============================================================================
# EXERCISE 4: Page Table Memory Overhead Calculator
# =============================================================================
def exercise_4():
    """
    TODO: Calculate the memory overhead of page tables for different
    scenarios.

    For each scenario, compute:
        - How many leaf-level page table pages are needed
        - How many upper-level pages are needed
        - Total page table memory
        - Overhead as a percentage of mapped memory

    Scenarios (4 KB pages, 8-byte PTEs, 4-level x86-64 paging):
        1. Process with 4 MB of mapped memory (contiguous)
        2. Process with 4 MB mapped across 1024 sparse 4 KB pages
           (each in a different PD region)
        3. Process with 1 GB contiguous mapping
        4. Process with 128 TB mapping (maximum user space)

    Return a list of dicts with keys:
        "scenario", "mapped_bytes", "leaf_pages", "upper_pages",
        "total_overhead", "overhead_pct"
    """
    pass


# =============================================================================
# EXERCISE 5: Inverted Page Table
# =============================================================================
def exercise_5():
    """
    TODO: Implement an inverted page table and compare it with the
    hierarchical approach.

    An inverted page table has one entry per physical frame (not per
    virtual page). Each entry stores (process_id, virtual_page_number).

    Implement:
        - insert(pid, vpn, pfn) -- map a virtual page to a physical frame
        - lookup(pid, vpn) -> pfn or None (linear search)
        - remove(pid, vpn) -- unmap

    Compare:
        - Memory usage: inverted PT (one entry per frame) vs hierarchical
          (one entry per mapped virtual page + overhead)
        - Lookup time: O(n) for inverted vs O(1) for hierarchical
        - Show how hash-based inverted tables improve lookup

    Test with 16 physical frames and multiple processes.
    Return the inverted page table and comparison stats.
    """
    pass


# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝

def solution_1():
    """Two-level page table simulator."""
    PAGE_SIZE = 4096
    OFFSET_BITS = 12
    L1_BITS = 10
    L2_BITS = 10

    class TwoLevelPageTable:
        def __init__(self):
            # First level: array of 1024 pointers to second-level tables
            self.l1 = [None] * (1 << L1_BITS)
            self.l2_tables_allocated = 0

        def _split_vpn(self, vpn):
            l2_index = vpn & ((1 << L2_BITS) - 1)
            l1_index = (vpn >> L2_BITS) & ((1 << L1_BITS) - 1)
            return l1_index, l2_index

        def insert(self, vpn, pfn):
            l1_idx, l2_idx = self._split_vpn(vpn)
            if self.l1[l1_idx] is None:
                # Allocate second-level table on demand
                self.l1[l1_idx] = [None] * (1 << L2_BITS)
                self.l2_tables_allocated += 1
            self.l1[l1_idx][l2_idx] = pfn

        def lookup(self, vpn):
            l1_idx, l2_idx = self._split_vpn(vpn)
            if self.l1[l1_idx] is None:
                return None
            return self.l1[l1_idx][l2_idx]

        def translate(self, virtual_address):
            vpn = virtual_address >> OFFSET_BITS
            offset = virtual_address & (PAGE_SIZE - 1)
            pfn = self.lookup(vpn)
            if pfn is None:
                raise Exception(f"Page fault: VPN {vpn:#x} not mapped")
            return (pfn << OFFSET_BITS) | offset

        def stats(self):
            mapped = sum(
                1 for l2 in self.l1 if l2 is not None
                for entry in l2 if entry is not None
            )
            return {
                "l2_tables_allocated": self.l2_tables_allocated,
                "total_mapped_pages": mapped,
                "memory_bytes": (1 + self.l2_tables_allocated) * PAGE_SIZE,
            }

    pt = TwoLevelPageTable()

    # Insert some mappings
    mappings = {0x00000: 0x100, 0x00001: 0x101, 0x00002: 0x102,
                0x003FF: 0x200, 0x00400: 0x300, 0xFFFFF: 0x500}

    print("  Inserting mappings:")
    for vpn, pfn in mappings.items():
        pt.insert(vpn, pfn)
        print(f"    VPN 0x{vpn:05x} -> PFN 0x{pfn:03x}")

    # Test lookups
    print("\n  Lookups:")
    for vpn in [0x00000, 0x00001, 0x003FF, 0x00400, 0xFFFFF, 0x00010]:
        pfn = pt.lookup(vpn)
        status = f"PFN 0x{pfn:03x}" if pfn is not None else "NOT MAPPED"
        print(f"    VPN 0x{vpn:05x} -> {status}")

    # Test full translation
    print("\n  Address translations:")
    test_addrs = [0x00000ABC, 0x00001000, 0x003FFFFF, 0x00400100]
    for va in test_addrs:
        try:
            pa = pt.translate(va)
            print(f"    VA 0x{va:08x} -> PA 0x{pa:08x}")
        except Exception as e:
            print(f"    VA 0x{va:08x} -> {e}")

    stats = pt.stats()
    print(f"\n  Stats: {stats}")
    return pt


def solution_2(virtual_address):
    """Parse x86-64 48-bit virtual address into page table indices."""
    # Mask to 48 bits (handle sign extension for kernel addresses)
    va = virtual_address & 0xFFFFFFFFFFFF

    offset     = va & 0xFFF
    pt_index   = (va >> 12) & 0x1FF
    pd_index   = (va >> 21) & 0x1FF
    pdpt_index = (va >> 30) & 0x1FF
    pml4_index = (va >> 39) & 0x1FF

    result = {
        "pml4_index":  pml4_index,
        "pdpt_index":  pdpt_index,
        "pd_index":    pd_index,
        "pt_index":    pt_index,
        "offset":      offset,
    }

    print(f"  Virtual Address: 0x{virtual_address:016x}")
    print(f"    PML4 index [47:39]: {pml4_index:>3d} (0x{pml4_index:03x})")
    print(f"    PDPT index [38:30]: {pdpt_index:>3d} (0x{pdpt_index:03x})")
    print(f"    PD   index [29:21]: {pd_index:>3d} (0x{pd_index:03x})")
    print(f"    PT   index [20:12]: {pt_index:>3d} (0x{pt_index:03x})")
    print(f"    Offset     [11:0]:  {offset:>3d} (0x{offset:03x})")

    # Verify reconstruction
    reconstructed = (
        (pml4_index << 39) | (pdpt_index << 30) |
        (pd_index << 21) | (pt_index << 12) | offset
    )
    assert reconstructed == va, "Reconstruction mismatch!"
    print(f"    Reconstructed:     0x{reconstructed:012x} [OK]")
    return result


def solution_3():
    """PTE bit manipulation for x86-64 style page table entries."""
    BIT_PRESENT   = 0
    BIT_RW        = 1
    BIT_USER      = 2
    BIT_ACCESSED  = 5
    BIT_DIRTY     = 6
    BIT_NX        = 63
    FRAME_SHIFT   = 12
    FRAME_MASK    = 0x000FFFFFFFFFF000  # bits 12-51

    def from_frame(frame, present=True, rw=True, user=True, nx=False):
        pte = (frame << FRAME_SHIFT)
        if present:  pte |= (1 << BIT_PRESENT)
        if rw:       pte |= (1 << BIT_RW)
        if user:     pte |= (1 << BIT_USER)
        if nx:       pte |= (1 << BIT_NX)
        return pte

    def is_present(pte):   return bool(pte & (1 << BIT_PRESENT))
    def is_writable(pte):  return bool(pte & (1 << BIT_RW))
    def is_user(pte):      return bool(pte & (1 << BIT_USER))
    def is_dirty(pte):     return bool(pte & (1 << BIT_DIRTY))
    def is_accessed(pte):  return bool(pte & (1 << BIT_ACCESSED))
    def is_nx(pte):        return bool(pte & (1 << BIT_NX))
    def get_frame(pte):    return (pte & FRAME_MASK) >> FRAME_SHIFT
    def set_dirty(pte):    return pte | (1 << BIT_DIRTY)
    def set_accessed(pte): return pte | (1 << BIT_ACCESSED)

    results = []

    # Test 1: Create a user-space read-write page
    pte1 = from_frame(0xABCDE, present=True, rw=True, user=True, nx=False)
    print(f"  PTE 1 (user RW page at frame 0xABCDE):")
    print(f"    Raw:       0x{pte1:016x}")
    print(f"    Present:   {is_present(pte1)}")
    print(f"    Writable:  {is_writable(pte1)}")
    print(f"    User:      {is_user(pte1)}")
    print(f"    NX:        {is_nx(pte1)}")
    print(f"    Frame:     0x{get_frame(pte1):x}")
    results.append(("user_rw_page", pte1, get_frame(pte1)))

    # Test 2: Kernel read-only code page (NX=0 for execute)
    pte2 = from_frame(0x12345, present=True, rw=False, user=False, nx=False)
    print(f"\n  PTE 2 (kernel code page at frame 0x12345):")
    print(f"    Raw:       0x{pte2:016x}")
    print(f"    Writable:  {is_writable(pte2)}")
    print(f"    User:      {is_user(pte2)}")
    results.append(("kernel_code", pte2, get_frame(pte2)))

    # Test 3: Data page with NX (no execute)
    pte3 = from_frame(0xFFF00, present=True, rw=True, user=True, nx=True)
    print(f"\n  PTE 3 (user data page, NX set):")
    print(f"    Raw:       0x{pte3:016x}")
    print(f"    NX:        {is_nx(pte3)}")
    results.append(("user_data_nx", pte3, get_frame(pte3)))

    # Test 4: Set dirty and accessed bits
    pte4 = set_dirty(set_accessed(pte1))
    print(f"\n  PTE 4 (PTE1 after access + write):")
    print(f"    Accessed:  {is_accessed(pte4)}")
    print(f"    Dirty:     {is_dirty(pte4)}")
    results.append(("dirty_accessed", pte4, get_frame(pte4)))

    # Test 5: Not-present page
    pte5 = from_frame(0x00000, present=False)
    print(f"\n  PTE 5 (not present -- swapped out):")
    print(f"    Present:   {is_present(pte5)}")
    print(f"    (OS can use bits 1-62 for swap location info)")
    results.append(("not_present", pte5, 0))

    return results


def solution_4():
    """Calculate page table memory overhead for different scenarios."""
    PAGE_SIZE = 4096
    PTE_SIZE = 8
    ENTRIES_PER_TABLE = PAGE_SIZE // PTE_SIZE  # 512

    results = []

    scenarios = [
        ("4 MB contiguous", 4 * 1024 * 1024, False),
        ("4 MB sparse (1024 scattered pages)", 4 * 1024 * 1024, True),
        ("1 GB contiguous", 1 * 1024 * 1024 * 1024, False),
        ("128 TB (full user space)", 128 * 1024**4, False),
    ]

    print(f"  Config: {PAGE_SIZE} B pages, {PTE_SIZE} B PTEs, "
          f"{ENTRIES_PER_TABLE} entries/table")
    print(f"  4-level paging: PML4 -> PDPT -> PD -> PT -> Page\n")

    for name, mapped_bytes, is_sparse in scenarios:
        num_pages = mapped_bytes // PAGE_SIZE

        if is_sparse:
            # Worst case: each page in a different PD entry
            # => each page needs its own PT, PD, PDPT (but shares PML4)
            leaf_tables = min(num_pages, num_pages)  # one PT per page worst case
            pd_tables = min(leaf_tables, num_pages)
            pdpt_tables = min(pd_tables, 512)
            pml4_tables = 1

            # More realistic: 1024 pages scattered across 1024 PD entries
            # means 1024 PTs, but they might share PDs
            leaf_tables = 1024
            pd_tables = math.ceil(1024 / 512)
            pdpt_tables = 1
            pml4_tables = 1
        else:
            # Contiguous mapping
            leaf_tables = math.ceil(num_pages / ENTRIES_PER_TABLE)
            pd_tables = math.ceil(leaf_tables / ENTRIES_PER_TABLE)
            pdpt_tables = math.ceil(pd_tables / ENTRIES_PER_TABLE)
            pml4_tables = 1

        upper_pages = pml4_tables + pdpt_tables + pd_tables
        total_pages = upper_pages + leaf_tables
        total_overhead = total_pages * PAGE_SIZE
        overhead_pct = (total_overhead / mapped_bytes * 100) if mapped_bytes > 0 else 0

        info = {
            "scenario": name,
            "mapped_bytes": mapped_bytes,
            "leaf_pages": leaf_tables,
            "upper_pages": upper_pages,
            "total_overhead": total_overhead,
            "overhead_pct": overhead_pct,
        }
        results.append(info)

        print(f"  {name}:")
        print(f"    Mapped memory:  {mapped_bytes:>15,} B")
        print(f"    Mapped pages:   {num_pages:>15,}")
        print(f"    Leaf PT pages:  {leaf_tables:>15,}")
        print(f"    Upper levels:   {upper_pages:>15,} "
              f"(PML4={pml4_tables}, PDPT={pdpt_tables}, PD={pd_tables})")
        print(f"    PT overhead:    {total_overhead:>15,} B")
        print(f"    Overhead %:     {overhead_pct:>14.4f}%")
        print()

    return results


def solution_5():
    """Inverted page table implementation and comparison."""
    NUM_FRAMES = 16

    class InvertedPageTable:
        """One entry per physical frame. Stores (pid, vpn) or None."""
        def __init__(self, num_frames):
            self.num_frames = num_frames
            self.table = [None] * num_frames  # (pid, vpn) per frame
            self.accesses = 0
            self.comparisons = 0

        def insert(self, pid, vpn, pfn):
            if pfn >= self.num_frames:
                raise ValueError(f"Frame {pfn} out of range")
            if self.table[pfn] is not None:
                old_pid, old_vpn = self.table[pfn]
                print(f"    Evicting PID={old_pid} VPN=0x{old_vpn:04x} "
                      f"from frame {pfn}")
            self.table[pfn] = (pid, vpn)

        def lookup(self, pid, vpn):
            """Linear search -- O(n) where n = number of frames."""
            self.accesses += 1
            for pfn, entry in enumerate(self.table):
                self.comparisons += 1
                if entry is not None and entry[0] == pid and entry[1] == vpn:
                    return pfn
            return None

        def remove(self, pid, vpn):
            for pfn, entry in enumerate(self.table):
                if entry is not None and entry[0] == pid and entry[1] == vpn:
                    self.table[pfn] = None
                    return True
            return False

        def dump(self):
            print(f"    {'Frame':>5}  {'PID':>4}  {'VPN':>8}")
            print(f"    {'-'*25}")
            for pfn, entry in enumerate(self.table):
                if entry:
                    pid, vpn = entry
                    print(f"    {pfn:>5}  {pid:>4}  0x{vpn:04x}")
                else:
                    print(f"    {pfn:>5}  {'--':>4}  {'--':>8}")

    ipt = InvertedPageTable(NUM_FRAMES)

    # Insert mappings for two processes
    print("  Inserting mappings:")
    mappings = [
        (1, 0x0000, 0), (1, 0x0001, 1), (1, 0x0002, 2), (1, 0x0003, 3),
        (1, 0x1000, 4), (1, 0x1001, 5),
        (2, 0x0000, 6), (2, 0x0001, 7), (2, 0x0002, 8),
        (2, 0x2000, 9), (2, 0x2001, 10),
    ]
    for pid, vpn, pfn in mappings:
        ipt.insert(pid, vpn, pfn)

    print("\n  Inverted Page Table:")
    ipt.dump()

    # Test lookups
    print("\n  Lookups:")
    test_lookups = [
        (1, 0x0000), (1, 0x0003), (1, 0x1000),
        (2, 0x0000), (2, 0x2001),
        (1, 0x9999),  # miss
        (3, 0x0000),  # miss (wrong PID)
    ]
    for pid, vpn in test_lookups:
        pfn = ipt.lookup(pid, vpn)
        if pfn is not None:
            print(f"    PID={pid} VPN=0x{vpn:04x} -> Frame {pfn}")
        else:
            print(f"    PID={pid} VPN=0x{vpn:04x} -> NOT FOUND")

    # Comparison
    print(f"\n  Performance stats:")
    print(f"    Lookups:      {ipt.accesses}")
    print(f"    Comparisons:  {ipt.comparisons}")
    print(f"    Avg comps/lookup: {ipt.comparisons/ipt.accesses:.1f}")

    print(f"\n  Memory comparison ({NUM_FRAMES} physical frames):")
    ipt_size = NUM_FRAMES * 12  # (pid=4B, vpn=4B, next=4B) per entry
    hier_size = (NUM_FRAMES * 8) + 4096  # PTEs + one upper-level page
    print(f"    Inverted PT:    {ipt_size:>6} bytes "
          f"(one entry per frame)")
    print(f"    Hierarchical:   {hier_size:>6} bytes "
          f"(PTEs + upper levels)")
    print(f"\n  Trade-off:")
    print(f"    Inverted:    O(n) lookup, O(frames) memory")
    print(f"    Hierarchical: O(1) lookup, O(mapped_pages) memory")
    print(f"    Hash-based inverted: O(1) avg lookup with chaining")

    return ipt


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 18: PAGE TABLES")
    print("=" * 60)

    print("\n--- Solution 1: Two-Level Page Table ---")
    solution_1()

    print("\n--- Solution 2: Parse x86-64 Virtual Address ---")
    for addr in [0x00007FFE12345678, 0x0000000000401000, 0xFFFF800000000000]:
        solution_2(addr)
        print()

    print("\n--- Solution 3: PTE Bit Manipulation ---")
    solution_3()

    print("\n--- Solution 4: Page Table Memory Overhead ---")
    solution_4()

    print("\n--- Solution 5: Inverted Page Table ---")
    solution_5()

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
