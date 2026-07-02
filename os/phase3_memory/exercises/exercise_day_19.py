"""
Exercise -- Day 19: TLB (Translation Lookaside Buffer)
=======================================================

Instructions:
    1. Answer the quiz by filling in your answers.
    2. Complete the TODO exercises below.
    3. Run this file: python exercise_day_19.py
    4. Solutions are at the bottom -- try before peeking!

=============================================================================
QUIZ (5 Multiple Choice Questions)
=============================================================================

Q1: What is the primary purpose of the TLB?
    A) To store recently evicted cache lines for faster reuse
    B) To cache virtual-to-physical address translations, avoiding
       expensive page table walks on every memory access
    C) To track which pages are dirty and need to be written to disk
    D) To manage the allocation of physical page frames

Q2: In a modern x86 CPU, what is the typical TLB hierarchy?
    A) A single unified TLB shared by all cores
    B) L1 split into ITLB (instructions) and DTLB (data), backed by a
       unified L2 STLB (Second-Level TLB)
    C) L1 DTLB only, with no L2 TLB
    D) L1 ITLB only, with a shared L2 DTLB

Q3: What is a TLB shootdown, and why is it expensive?
    A) Flushing a single TLB entry, which takes 1 cycle
    B) When a page table entry is modified (e.g., page unmapped), ALL cores
       that may have cached that translation must invalidate their TLB
       entries -- this requires sending IPIs (Inter-Processor Interrupts)
       and waiting for acknowledgment from each core
    C) The CPU automatically updates all TLBs via hardware broadcast
    D) Removing stale entries from the page table itself

Q4: What do ASID (Address Space ID) and PCID (Process Context ID) provide?
    A) They uniquely identify processes for the scheduler
    B) They tag TLB entries with the address space they belong to, allowing
       TLB entries from multiple processes to coexist -- this avoids full
       TLB flushes on context switches
    C) They encrypt page table entries for security
    D) They assign priority levels to memory accesses

Q5: How do huge pages (2MB or 1GB) improve TLB performance?
    A) They reduce the size of each TLB entry
    B) Each TLB entry covers a much larger memory region (2MB vs 4KB),
       so fewer TLB entries are needed to cover the same working set --
       a single 2MB huge page TLB entry replaces 512 regular 4KB entries
    C) They make TLB lookups faster by using simpler hardware
    D) They eliminate the need for TLB entirely

=============================================================================
QUIZ ANSWERS
=============================================================================

Q1 = B  Every memory access requires translating a virtual address to a
        physical address. Without the TLB, the CPU must walk the multi-level
        page table (4 levels on x86-64) for every access, costing ~200
        cycles per walk. The TLB caches recent translations so most accesses
        (>99% in well-behaved workloads) resolve in 1-2 cycles. A TLB miss
        on a hot path is one of the most expensive per-access penalties.

Q2 = B  Modern Intel/AMD CPUs split the L1 TLB into ITLB (~128 entries for
        code fetches) and DTLB (~64 entries for data accesses), both fully
        associative. Behind them sits the unified L2 STLB (~1024-2048
        entries, typically 8-12 way associative) that catches L1 TLB misses.
        An STLB miss triggers a full page table walk via the hardware page
        walker.

Q3 = B  TLB shootdowns are one of the most expensive operations in a
        multiprocessor OS. When a page mapping changes (munmap, mprotect,
        copy-on-write), the kernel must ensure no core uses a stale
        translation. It sends IPIs to all cores that might have cached the
        entry, each core flushes its TLB entry, and sends acknowledgment.
        This costs 1-10+ microseconds depending on core count, making
        frequent munmap/mprotect calls very expensive for HFT systems.

Q4 = B  Without ASID/PCID, a context switch requires flushing the entire
        TLB because the new process has different address mappings. With
        PCID (x86) or ASID (ARM), each TLB entry is tagged with the address
        space it belongs to. On context switch, the CPU just switches the
        active PCID -- old entries remain valid and may be reused if the
        previous process runs again on the same core. Intel supports 4096
        PCIDs. This became critical after Meltdown mitigations (KPTI)
        doubled the context switch rate between user and kernel spaces.

Q5 = B  A standard 4KB page TLB entry covers 4KB. A 2MB huge page TLB entry
        covers 2MB (512x more) using the same single TLB slot. For a working
        set of 256MB, you need 65,536 regular TLB entries but only 128 huge
        page entries. Since DTLB typically has only 64 entries and STLB has
        ~1536 entries, huge pages dramatically reduce TLB miss rates for
        large working sets. HFT systems routinely use huge pages for market
        data buffers, order books, and shared memory regions.
"""

import math
import random
from collections import OrderedDict, defaultdict
# ─────────────────────────────────────────────────────────────────────
# INTERVIEW SIMULATION
# Difficulty: Medium    Time limit: 20 minutes
# Set a timer. No peeking at solutions until time is up.
# ─────────────────────────────────────────────────────────────────────


# =============================================================================
# EXERCISE 1: TLB Lookup Simulator
# =============================================================================
def tlb_lookup_simulator(tlb_size, accesses):
    """
    TODO: Simulate a fully-associative TLB with ASID support.

    Model a TLB as a fixed-size cache of (ASID, VPN) -> PPN mappings with
    LRU eviction. For each access, determine if it is a TLB hit or miss.

    On a miss, "walk" the page table (just look up the mapping in a provided
    page table dict) and insert the entry into the TLB, evicting the LRU
    entry if the TLB is full.

    Args:
        tlb_size: int, number of entries the TLB can hold.
        accesses: list of dicts, each with:
            {"asid": int,             # address space identifier
             "vpn": int,              # virtual page number
             "page_table": dict}      # vpn -> ppn mapping for this access's
                                      # address space

    Returns:
        dict with:
            {"total_accesses": int,
             "hits": int,
             "misses": int,
             "hit_rate": float,          # hits / total
             "evictions": int,           # times an entry was evicted
             "access_log": list of dict} # per-access: {"asid", "vpn", "hit": bool,
                                         #              "ppn": int, "evicted": ...}

    Notes:
        - TLB entries are keyed by (asid, vpn).
        - Use LRU (Least Recently Used) for eviction. An OrderedDict or
          similar structure works well.
        - If (asid, vpn) is found in TLB, it is a hit -- move to MRU position.
        - If not found, it is a miss -- look up page_table[vpn] for the PPN,
          insert into TLB, evict LRU if full.

    Example:
        >>> accesses = [{"asid": 1, "vpn": 0x10, "page_table": {0x10: 0xA0}},
        ...             {"asid": 1, "vpn": 0x10, "page_table": {0x10: 0xA0}}]
        >>> result = tlb_lookup_simulator(4, accesses)
        >>> result["hits"]  # 1
    """
    pass


# =============================================================================
# EXERCISE 2: TLB Coverage Calculator
# =============================================================================
def tlb_coverage(dtlb_entries, stlb_entries, page_sizes_kb):
    """
    TODO: Calculate the maximum memory coverage of the TLB for different
    page sizes.

    Args:
        dtlb_entries: int, number of L1 DTLB entries.
        stlb_entries: int, number of L2 STLB entries.
        page_sizes_kb: list of int, page sizes to evaluate in KB
            (e.g., [4, 2048, 1048576] for 4KB, 2MB, 1GB).

    Returns:
        dict with:
            {"results": list of dict,
                 # Each: {"page_size_kb": int,
                 #        "dtlb_coverage_mb": float,
                 #        "stlb_coverage_mb": float,
                 #        "total_coverage_mb": float,
                 #        "coverage_ratio": float}  # vs 4KB baseline total
             "recommendation": str}  # which page size to use for large datasets

    Notes:
        - Coverage = num_entries * page_size.
        - total_coverage = (dtlb_entries + stlb_entries) * page_size.
        - coverage_ratio = total_coverage for this page size / total_coverage
          for 4KB pages.
        - Recommendation: suggest huge pages if a larger page size gives
          100x+ coverage improvement.

    Example:
        >>> result = tlb_coverage(64, 1536, [4, 2048])
        >>> result["results"][0]["dtlb_coverage_mb"]  # 0.25 (64 * 4KB)
    """
    pass


# =============================================================================
# EXERCISE 3: TLB Shootdown Cost Estimator
# =============================================================================
def tlb_shootdown_cost(num_cores, ipi_latency_ns, tlb_flush_ns,
                       num_pages, shootdown_batch_size=1):
    """
    TODO: Estimate the total cost of TLB shootdown operations.

    When pages are unmapped, the kernel must invalidate corresponding TLB
    entries on all cores. This involves:
        1. Initiating core sends IPIs to (num_cores - 1) remote cores.
        2. Each remote core receives the IPI and flushes the TLB entries.
        3. Initiating core waits for all acknowledgments.

    Args:
        num_cores: int, total number of cores in the system.
        ipi_latency_ns: float, round-trip time for an IPI (send + ack).
        tlb_flush_ns: float, time to flush one TLB entry on a core.
        num_pages: int, number of pages being unmapped.
        shootdown_batch_size: int, how many pages are batched per shootdown
            (default 1 = one IPI round per page; higher = amortize IPI cost).

    Returns:
        dict with:
            {"num_shootdowns": int,           # ceil(num_pages / batch_size)
             "ipis_per_shootdown": int,       # num_cores - 1
             "flush_cost_per_core_ns": float, # batch_size * tlb_flush_ns
             "per_shootdown_ns": float,       # ipi_latency + flush_cost
             "total_cost_ns": float,
             "total_cost_us": float}

    Notes:
        - IPI is broadcast (one round-trip covers all cores simultaneously,
          but you wait for the slowest -- model as single ipi_latency).
        - Flush cost per shootdown = min(batch_size, num_pages_remaining)
          * tlb_flush_ns per core. In this simplified model, just use
          batch_size * tlb_flush_ns.
        - per_shootdown = ipi_latency + flush_cost_per_core.
        - total = num_shootdowns * per_shootdown.

    Example:
        >>> result = tlb_shootdown_cost(8, 5000, 50, 100, 10)
        >>> result["num_shootdowns"]  # 10
    """
    pass


# =============================================================================
# EXERCISE 4: PCID/ASID Address Space Tracker
# =============================================================================
def pcid_tracker(max_pcids, context_switches):
    """
    TODO: Simulate PCID (Process Context ID) management across context
    switches, tracking when TLB entries can be reused vs. when a TLB
    flush is needed.

    The CPU has a limited number of PCIDs (e.g., 4096 on Intel). Each
    active address space is assigned a PCID. When we run out of PCIDs,
    we must reclaim one (evict the LRU address space) and flush its
    TLB entries.

    Args:
        max_pcids: int, maximum number of PCIDs available.
        context_switches: list of int, sequence of process IDs that are
            switched to. Example: [1, 2, 3, 1, 4, 2, 5, ...]

    Returns:
        dict with:
            {"total_switches": int,
             "pcid_hits": int,       # process already had a PCID assigned
             "pcid_misses": int,     # new PCID assignment needed
             "flushes": int,         # times a PCID had to be reclaimed (LRU evict)
             "hit_rate": float,      # pcid_hits / total_switches
             "pcid_assignments": dict,  # final state: pid -> pcid
             "log": list of dict}    # per-switch: {"pid", "pcid", "hit": bool,
                                     #              "evicted_pid": int or None}

    Notes:
        - Use LRU to decide which PCID to reclaim when all are in use.
        - A "hit" means the process already has a valid PCID (no flush needed).
        - A "miss" means we assign a new PCID (free slot or LRU eviction).
        - When evicting, the evicted process loses its PCID and its TLB
          entries effectively become invalid.

    Example:
        >>> result = pcid_tracker(3, [1, 2, 3, 1, 4, 1])
        >>> result["pcid_hits"]  # 2 (second access to pid 1, and final pid 1)
    """
    pass


# =============================================================================
# EXERCISE 5: Working Set Size vs TLB Coverage Analyzer
# =============================================================================
def working_set_vs_tlb(working_set_kb, access_pattern, dtlb_entries,
                       stlb_entries, page_size_kb=4):
    """
    TODO: Analyze whether a workload's memory access pattern fits within
    TLB coverage, and estimate the TLB miss rate.

    Args:
        working_set_kb: float, total working set size in KB.
        access_pattern: str, one of:
            "sequential" - accesses pages in order, good spatial locality.
            "random" - accesses pages uniformly at random.
            "hot_cold" - 80% of accesses hit 20% of pages (Pareto).
        dtlb_entries: int, number of L1 DTLB entries.
        stlb_entries: int, number of L2 STLB entries.
        page_size_kb: int, page size in KB (default 4).

    Returns:
        dict with:
            {"total_pages": int,
             "dtlb_coverage_pages": int,      # min(dtlb_entries, total_pages)
             "stlb_coverage_pages": int,      # min(stlb_entries, total_pages)
             "fits_in_dtlb": bool,
             "fits_in_stlb": bool,
             "estimated_dtlb_miss_rate": float,
             "estimated_stlb_miss_rate": float,
             "estimated_miss_penalty_ns": float,  # stlb_miss_rate * 200ns per access
             "recommendation": str}

    Notes:
        - For "sequential": DTLB miss rate is approximately
          max(0, 1 - dtlb_entries / total_pages) if total_pages > dtlb_entries
          (every new page outside TLB causes a miss, but hits on revisits are
          high). Simplified: if fits in DTLB, miss_rate ~ 1/total_pages
          (compulsory only). If doesn't fit, miss_rate ~ 1/dtlb_entries
          (one miss per TLB-sized window).
        - For "random": DTLB miss rate ~= max(0, 1 - dtlb_entries / total_pages)
        - For "hot_cold": 80% of accesses hit 20% of pages. Effective working
          set for hits = 0.2 * total_pages. Miss rate for the hot set depends
          on whether hot_pages fit in TLB.
        - STLB miss rate: same logic but with stlb_entries as the cache size.
          Only STLB misses (misses in both DTLB and STLB) trigger page walks.
        - Miss penalty: use 200ns as the average page-table walk cost.

    Example:
        >>> result = working_set_vs_tlb(1024, "random", 64, 1536, 4)
        >>> result["total_pages"]  # 256
    """
    pass


# ============================================================================
# ╔═══════════════════════════════════════════════════════════════════╗
# ║                    STOP — SOLUTIONS BELOW                        ║
# ║   Try all exercises above before scrolling past this point.      ║
# ╚═══════════════════════════════════════════════════════════════════╝
# ============================================================================


def solution_tlb_lookup_simulator(tlb_size, accesses):
    """Solution: Fully-associative TLB with ASID and LRU eviction."""
    # TLB: OrderedDict keyed by (asid, vpn), value is ppn
    # OrderedDict maintains insertion order; we move to end on access (MRU)
    tlb = OrderedDict()
    hits = 0
    misses = 0
    evictions = 0
    access_log = []

    for acc in accesses:
        asid = acc["asid"]
        vpn = acc["vpn"]
        pt = acc["page_table"]
        key = (asid, vpn)

        if key in tlb:
            # TLB hit -- move to MRU
            ppn = tlb[key]
            tlb.move_to_end(key)
            hits += 1
            access_log.append({"asid": asid, "vpn": vpn, "hit": True,
                                "ppn": ppn, "evicted": None})
        else:
            # TLB miss -- page table walk
            ppn = pt.get(vpn, -1)
            evicted = None
            if len(tlb) >= tlb_size:
                # Evict LRU (first item)
                evicted_key, _ = tlb.popitem(last=False)
                evicted = {"asid": evicted_key[0], "vpn": evicted_key[1]}
                evictions += 1
            tlb[key] = ppn
            misses += 1
            access_log.append({"asid": asid, "vpn": vpn, "hit": False,
                                "ppn": ppn, "evicted": evicted})

    total = hits + misses
    hit_rate = hits / total if total > 0 else 0.0

    result = {
        "total_accesses": total,
        "hits": hits,
        "misses": misses,
        "hit_rate": round(hit_rate, 4),
        "evictions": evictions,
        "access_log": access_log,
    }

    print("  TLB Lookup Simulator:")
    print(f"    TLB size: {tlb_size} entries")
    print(f"    Total accesses: {total}")
    print(f"    Hits: {hits}, Misses: {misses}")
    print(f"    Hit rate: {hit_rate:.2%}")
    print(f"    Evictions: {evictions}")
    print(f"    Access log (first 10):")
    for entry in access_log[:10]:
        status = "HIT " if entry["hit"] else "MISS"
        evict_str = ""
        if entry["evicted"]:
            evict_str = (f" (evicted ASID={entry['evicted']['asid']} "
                         f"VPN=0x{entry['evicted']['vpn']:x})")
        print(f"      {status} ASID={entry['asid']} VPN=0x{entry['vpn']:x} "
              f"-> PPN=0x{entry['ppn']:x}{evict_str}")
    return result


def solution_tlb_coverage(dtlb_entries, stlb_entries, page_sizes_kb):
    """Solution: Calculate TLB coverage for different page sizes."""
    results = []
    baseline_total = None

    for ps_kb in page_sizes_kb:
        dtlb_cov_kb = dtlb_entries * ps_kb
        stlb_cov_kb = stlb_entries * ps_kb
        total_cov_kb = (dtlb_entries + stlb_entries) * ps_kb

        dtlb_cov_mb = dtlb_cov_kb / 1024
        stlb_cov_mb = stlb_cov_kb / 1024
        total_cov_mb = total_cov_kb / 1024

        if baseline_total is None:
            baseline_total = total_cov_mb

        ratio = total_cov_mb / baseline_total if baseline_total > 0 else 0

        results.append({
            "page_size_kb": ps_kb,
            "dtlb_coverage_mb": round(dtlb_cov_mb, 4),
            "stlb_coverage_mb": round(stlb_cov_mb, 4),
            "total_coverage_mb": round(total_cov_mb, 4),
            "coverage_ratio": round(ratio, 1),
        })

    # Recommendation
    best = max(results, key=lambda r: r["total_coverage_mb"])
    if best["coverage_ratio"] >= 100:
        recommendation = (f"Use {best['page_size_kb']}KB huge pages for large "
                          f"datasets -- {best['coverage_ratio']:.0f}x more "
                          f"coverage than 4KB pages")
    else:
        recommendation = "4KB pages may suffice for this workload"

    result = {"results": results, "recommendation": recommendation}

    print("  TLB Coverage Calculator:")
    print(f"    DTLB entries: {dtlb_entries}, STLB entries: {stlb_entries}")
    print(f"    {'Page Size':>12s} {'DTLB Cover':>12s} {'STLB Cover':>12s} "
          f"{'Total':>12s} {'Ratio':>8s}")
    print(f"    {'-'*12} {'-'*12} {'-'*12} {'-'*12} {'-'*8}")
    for r in results:
        ps = r["page_size_kb"]
        if ps >= 1048576:
            ps_str = f"{ps // 1048576} GB"
        elif ps >= 1024:
            ps_str = f"{ps // 1024} MB"
        else:
            ps_str = f"{ps} KB"

        def fmt_mb(mb):
            if mb >= 1024:
                return f"{mb/1024:.1f} GB"
            return f"{mb:.2f} MB"

        print(f"    {ps_str:>12s} {fmt_mb(r['dtlb_coverage_mb']):>12s} "
              f"{fmt_mb(r['stlb_coverage_mb']):>12s} "
              f"{fmt_mb(r['total_coverage_mb']):>12s} "
              f"{r['coverage_ratio']:>7.0f}x")
    print(f"    Recommendation: {recommendation}")
    return result


def solution_tlb_shootdown_cost(num_cores, ipi_latency_ns, tlb_flush_ns,
                                num_pages, shootdown_batch_size=1):
    """Solution: Estimate TLB shootdown cost."""
    num_shootdowns = math.ceil(num_pages / shootdown_batch_size)
    ipis_per_shootdown = num_cores - 1
    flush_cost_per_core = shootdown_batch_size * tlb_flush_ns
    per_shootdown = ipi_latency_ns + flush_cost_per_core
    total_ns = num_shootdowns * per_shootdown
    total_us = total_ns / 1000.0

    result = {
        "num_shootdowns": num_shootdowns,
        "ipis_per_shootdown": ipis_per_shootdown,
        "flush_cost_per_core_ns": flush_cost_per_core,
        "per_shootdown_ns": per_shootdown,
        "total_cost_ns": total_ns,
        "total_cost_us": round(total_us, 2),
    }

    print("  TLB Shootdown Cost Estimator:")
    print(f"    Cores: {num_cores}, Pages to unmap: {num_pages}")
    print(f"    IPI round-trip: {ipi_latency_ns} ns")
    print(f"    TLB flush per entry: {tlb_flush_ns} ns")
    print(f"    Batch size: {shootdown_batch_size}")
    print(f"    Shootdown rounds: {num_shootdowns}")
    print(f"    IPIs per round: {ipis_per_shootdown}")
    print(f"    Flush cost per core per round: {flush_cost_per_core} ns")
    print(f"    Cost per round: {per_shootdown:,.0f} ns")
    print(f"    Total cost: {total_ns:,.0f} ns ({total_us:.1f} us)")
    return result


def solution_pcid_tracker(max_pcids, context_switches):
    """Solution: Simulate PCID management with LRU eviction."""
    # pid -> pcid mapping, using OrderedDict for LRU
    pid_to_pcid = OrderedDict()
    next_pcid = 0
    pcid_hits = 0
    pcid_misses = 0
    flushes = 0
    log = []

    for pid in context_switches:
        if pid in pid_to_pcid:
            # PCID hit -- process already has a valid PCID
            pcid = pid_to_pcid[pid]
            pid_to_pcid.move_to_end(pid)  # mark as MRU
            pcid_hits += 1
            log.append({"pid": pid, "pcid": pcid, "hit": True,
                         "evicted_pid": None})
        else:
            # PCID miss -- need to assign a new PCID
            evicted_pid = None
            if len(pid_to_pcid) >= max_pcids:
                # Evict LRU process
                evicted_pid, evicted_pcid = pid_to_pcid.popitem(last=False)
                pcid = evicted_pcid  # reuse the evicted PCID
                flushes += 1
            else:
                pcid = next_pcid
                next_pcid += 1

            pid_to_pcid[pid] = pcid
            pcid_misses += 1
            log.append({"pid": pid, "pcid": pcid, "hit": False,
                         "evicted_pid": evicted_pid})

    total = len(context_switches)
    hit_rate = pcid_hits / total if total > 0 else 0.0

    result = {
        "total_switches": total,
        "pcid_hits": pcid_hits,
        "pcid_misses": pcid_misses,
        "flushes": flushes,
        "hit_rate": round(hit_rate, 4),
        "pcid_assignments": dict(pid_to_pcid),
        "log": log,
    }

    print("  PCID/ASID Address Space Tracker:")
    print(f"    Max PCIDs: {max_pcids}")
    print(f"    Total context switches: {total}")
    print(f"    PCID hits: {pcid_hits} (reused existing PCID, no flush)")
    print(f"    PCID misses: {pcid_misses} (new PCID assigned)")
    print(f"    Flushes (evictions): {flushes}")
    print(f"    PCID hit rate: {hit_rate:.2%}")
    print(f"    Context switch log:")
    for entry in log:
        status = "HIT " if entry["hit"] else "MISS"
        evict_str = ""
        if entry["evicted_pid"] is not None:
            evict_str = f" (evicted PID {entry['evicted_pid']})"
        print(f"      {status} PID={entry['pid']:3d} -> PCID={entry['pcid']}"
              f"{evict_str}")
    return result


def solution_working_set_vs_tlb(working_set_kb, access_pattern, dtlb_entries,
                                stlb_entries, page_size_kb=4):
    """Solution: Analyze if a workload's access pattern fits in TLB."""
    total_pages = math.ceil(working_set_kb / page_size_kb)
    dtlb_cov = min(dtlb_entries, total_pages)
    stlb_cov = min(stlb_entries, total_pages)

    fits_dtlb = total_pages <= dtlb_entries
    fits_stlb = total_pages <= stlb_entries

    if access_pattern == "sequential":
        # Sequential access has good spatial locality.
        # Miss rate ~ 1/dtlb_entries (one compulsory miss per TLB window)
        if fits_dtlb:
            dtlb_miss = 1.0 / total_pages if total_pages > 0 else 0
        else:
            dtlb_miss = 1.0 / dtlb_entries if dtlb_entries > 0 else 1.0

        if fits_stlb:
            stlb_miss = 1.0 / total_pages if total_pages > 0 else 0
        else:
            stlb_miss = 1.0 / stlb_entries if stlb_entries > 0 else 1.0

    elif access_pattern == "random":
        # Random: miss rate ~ (1 - entries/total_pages) if entries < total
        if fits_dtlb:
            dtlb_miss = 0.0
        else:
            dtlb_miss = max(0, 1.0 - dtlb_entries / total_pages)

        if fits_stlb:
            stlb_miss = 0.0
        else:
            stlb_miss = max(0, 1.0 - stlb_entries / total_pages)

    elif access_pattern == "hot_cold":
        # 80/20 rule: 80% of accesses hit 20% of pages
        hot_pages = max(1, int(0.2 * total_pages))
        cold_pages = total_pages - hot_pages

        # Hot set miss rate depends on if hot pages fit in TLB
        if hot_pages <= dtlb_entries:
            hot_dtlb_miss = 0.0
        else:
            hot_dtlb_miss = max(0, 1.0 - dtlb_entries / hot_pages)
        # Cold set miss rate is high
        cold_dtlb_miss = max(0, 1.0 - dtlb_entries / total_pages)
        dtlb_miss = 0.8 * hot_dtlb_miss + 0.2 * cold_dtlb_miss

        if hot_pages <= stlb_entries:
            hot_stlb_miss = 0.0
        else:
            hot_stlb_miss = max(0, 1.0 - stlb_entries / hot_pages)
        cold_stlb_miss = max(0, 1.0 - stlb_entries / total_pages)
        stlb_miss = 0.8 * hot_stlb_miss + 0.2 * cold_stlb_miss
    else:
        dtlb_miss = 0.5
        stlb_miss = 0.1

    # Only STLB misses trigger page walks (200ns each)
    miss_penalty_ns = stlb_miss * 200.0

    # Recommendation
    if fits_dtlb:
        rec = (f"Working set ({total_pages} pages) fits in DTLB "
               f"({dtlb_entries} entries). Excellent TLB performance expected.")
    elif fits_stlb:
        rec = (f"Working set fits in STLB but not DTLB. L1 TLB misses will "
               f"be caught by STLB (~10ns penalty). Consider huge pages to "
               f"fit in DTLB.")
    else:
        huge_pages_needed = math.ceil(working_set_kb / 2048)
        rec = (f"Working set ({total_pages} pages) exceeds both DTLB and "
               f"STLB. High TLB miss rate expected ({stlb_miss:.1%}). "
               f"STRONGLY recommend 2MB huge pages ({huge_pages_needed} "
               f"entries needed).")

    result = {
        "total_pages": total_pages,
        "dtlb_coverage_pages": dtlb_cov,
        "stlb_coverage_pages": stlb_cov,
        "fits_in_dtlb": fits_dtlb,
        "fits_in_stlb": fits_stlb,
        "estimated_dtlb_miss_rate": round(dtlb_miss, 4),
        "estimated_stlb_miss_rate": round(stlb_miss, 4),
        "estimated_miss_penalty_ns": round(miss_penalty_ns, 2),
        "recommendation": rec,
    }

    print("  Working Set vs TLB Coverage:")
    print(f"    Working set: {working_set_kb} KB ({total_pages} pages "
          f"@ {page_size_kb}KB)")
    print(f"    Access pattern: {access_pattern}")
    print(f"    DTLB: {dtlb_entries} entries (covers {dtlb_cov} pages)")
    print(f"    STLB: {stlb_entries} entries (covers {stlb_cov} pages)")
    print(f"    Fits in DTLB: {fits_dtlb}")
    print(f"    Fits in STLB: {fits_stlb}")
    print(f"    Est. DTLB miss rate: {dtlb_miss:.2%}")
    print(f"    Est. STLB miss rate: {stlb_miss:.2%}")
    print(f"    Est. miss penalty:   {miss_penalty_ns:.1f} ns/access")
    print(f"    Recommendation: {rec}")
    return result


# =============================================================================
# MAIN
# =============================================================================
if __name__ == "__main__":
    print("\n" + "=" * 60)
    print("  EXERCISE -- DAY 19: TLB (TRANSLATION LOOKASIDE BUFFER)")
    print("=" * 60)

    # ------------------------------------------------------------------
    print("\n--- Solution 1: TLB Lookup Simulator ---")
    pt1 = {0x10: 0xA0, 0x11: 0xA1, 0x12: 0xA2, 0x20: 0xB0, 0x21: 0xB1}
    pt2 = {0x10: 0xC0, 0x30: 0xD0, 0x31: 0xD1}
    accesses = [
        {"asid": 1, "vpn": 0x10, "page_table": pt1},
        {"asid": 1, "vpn": 0x11, "page_table": pt1},
        {"asid": 2, "vpn": 0x10, "page_table": pt2},  # diff ASID, same VPN
        {"asid": 1, "vpn": 0x10, "page_table": pt1},  # hit
        {"asid": 1, "vpn": 0x12, "page_table": pt1},
        {"asid": 1, "vpn": 0x20, "page_table": pt1},  # evicts LRU if TLB full
        {"asid": 2, "vpn": 0x30, "page_table": pt2},
        {"asid": 1, "vpn": 0x10, "page_table": pt1},  # was it evicted?
        {"asid": 1, "vpn": 0x21, "page_table": pt1},
        {"asid": 2, "vpn": 0x10, "page_table": pt2},  # check ASID separation
    ]
    solution_tlb_lookup_simulator(4, accesses)

    # ------------------------------------------------------------------
    print("\n--- Solution 2: TLB Coverage Calculator ---")
    solution_tlb_coverage(64, 1536, [4, 2048, 1048576])

    # ------------------------------------------------------------------
    print("\n--- Solution 3: TLB Shootdown Cost ---")
    print("\n  Scenario A: Small unmap (10 pages, 8 cores)")
    solution_tlb_shootdown_cost(
        num_cores=8, ipi_latency_ns=5000, tlb_flush_ns=50,
        num_pages=10, shootdown_batch_size=1,
    )

    print("\n  Scenario B: Large unmap with batching (1000 pages, 32 cores)")
    solution_tlb_shootdown_cost(
        num_cores=32, ipi_latency_ns=8000, tlb_flush_ns=50,
        num_pages=1000, shootdown_batch_size=64,
    )

    print("\n  Scenario C: munmap in HFT hot path (1 page, 16 cores)")
    solution_tlb_shootdown_cost(
        num_cores=16, ipi_latency_ns=5000, tlb_flush_ns=50,
        num_pages=1, shootdown_batch_size=1,
    )

    # ------------------------------------------------------------------
    print("\n--- Solution 4: PCID/ASID Address Space Tracker ---")
    print("\n  Scenario A: Enough PCIDs for all processes")
    solution_pcid_tracker(8, [1, 2, 3, 1, 2, 4, 3, 1, 5, 2])

    print("\n  Scenario B: PCID pressure (only 3 PCIDs, 5 processes)")
    solution_pcid_tracker(3, [1, 2, 3, 4, 5, 1, 2, 3, 4, 5, 1, 1, 2])

    # ------------------------------------------------------------------
    print("\n--- Solution 5: Working Set vs TLB Coverage ---")
    print("\n  Scenario A: Small working set (256KB, random, 4KB pages)")
    solution_working_set_vs_tlb(256, "random", 64, 1536, 4)

    print("\n  Scenario B: Medium working set (64MB, random, 4KB pages)")
    solution_working_set_vs_tlb(64 * 1024, "random", 64, 1536, 4)

    print("\n  Scenario C: Medium working set with huge pages (64MB, random, 2MB)")
    solution_working_set_vs_tlb(64 * 1024, "random", 64, 1536, 2048)

    print("\n  Scenario D: Large HFT order book (256MB, hot_cold, 4KB)")
    solution_working_set_vs_tlb(256 * 1024, "hot_cold", 64, 1536, 4)

    print("\n  Scenario E: Same order book with 2MB huge pages")
    solution_working_set_vs_tlb(256 * 1024, "hot_cold", 64, 1536, 2048)

    print("\n" + "=" * 60)
    print("  All exercises complete!")
    print("=" * 60 + "\n")
