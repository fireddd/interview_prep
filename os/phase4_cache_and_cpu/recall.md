# Recall — Phase 4: Cache & CPU

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track os/phase4_cache_and_cpu`.

## Day 27 — Cache Hierarchy: L1 / L2 / L3 and Associativity
- Q: Give the latency/size ladder from L1 to DRAM, and the one number that
     matters most for HFT.
  A: L1 ~32-48 KB, ~1 ns (4-5 cyc); L2 ~256 KB-1 MB, ~4 ns (12-14 cyc); L3
     ~8-64 MB shared, ~10-40 ns (30-70 cyc); DRAM ~60-100 ns (200+ cyc). The
     headline: an L1 hit is ~100x faster than DRAM, so one miss ≈ 100 ns ≈
     ~300 instructions of lost work.
- Q: Decompose an address for a cache with S sets, E ways, B-byte blocks — and
     contrast direct-mapped vs set-associative vs fully-associative.
  A: Capacity = S×E×B; address = [Tag | Set Index (log2 S) | Block Offset
     (log2 B)]. Direct-mapped (E=1): one line per set, fastest lookup, worst
     conflict misses. Set-associative (E=2..16): balance. Fully-associative
     (S=1): fewest conflicts but needs N comparators/CAM — only for tiny caches
     (TLB, victim, store buffer).
- Q: Why is L1 split into L1i and L1d while L2/L3 are unified?
  A: In a superscalar pipeline the fetch unit and the load/store unit run in
     parallel; a unified L1 would be a structural hazard (dual-ported SRAM or
     stalls). Splitting removes it and lets L1i optimise for sequential read-only
     and L1d for random RW + store forwarding + MESI. L2+ have lower bandwidth
     demand so duplication isn't worth the die area.
- Q: Why do real L1 caches settle on ~8-way associativity rather than going
     fully associative?
  A: Hennessy-Patterson diminishing returns: 2-way ≈ 85% of DM miss rate, 4-way
     ≈ 95% of 2-way, and past 8-way the gains vanish. 8-way kills nearly all
     conflict misses while keeping tag comparison at 4-5 cycles — full
     associativity would add latency, power, and area for no real win.

## Day 28 — Cache Lines: The Fundamental Unit of Memory Transfer
- Q: What is a cache line and why does reading one byte cost you 64?
  A: The cache line (64 B on x86-64) is the smallest unit of transfer between
     memory and cache. Any access fetches the whole aligned block, so reading
     one int pulls in 15 neighbours — this is what makes spatial locality pay
     off, and what makes wasted bytes in a line pure lost bandwidth.
- Q: SoA vs AoS — what's the cache-line efficiency when you scan one field of an
     F-field record?
  A: AoS interleaves all fields, so a single-field scan loads whole records and
     uses only 1/F of each fetched line. SoA stores each field contiguously, so
     the scan gets ~100% line utilisation. That's why HFT uses columnar
     (struct-of-arrays) market data.
- Q: How does access stride change cache-line utilisation, and when does a large
     stride start causing capacity misses?
  A: With element size E and line L=64 B: stride 1 → 100%; stride S with S·E<L →
     1/S of the line used; once S·E≥L you touch at most one element per line
     (E/L, e.g. 12.5% for doubles). Big strides pollute a full line per element,
     evicting useful data → capacity misses even though total data is unchanged.
- Q: Why can a single misaligned value double your memory traffic?
  A: If a value straddles a 64-byte boundary it lives in two cache lines, so one
     access must load BOTH lines. Aligning hot structs (alignas(64) /
     __attribute__((aligned(64)))) keeps each access to a single line.
- Q: What cache-line size do you quote in an interview, and where's the gotcha?
  A: x86-64 = 64 bytes (the answer to give — HFT runs on x86). Apple Silicon
     P-cores actually use 128-byte lines; ARM in general is 64 or 128 B. So when
     writing portable padding, pad to 128 B to be safe.

## Day 29 — False Sharing: The Silent Performance Killer
- Q: Define false sharing and explain the MESI mechanism that makes it so
     expensive even though the threads touch different variables.
  A: Two threads write different variables that sit on the SAME 64-byte line.
     Because the line is the coherence unit, any write invalidates the whole
     line on every other core. The line ping-pongs: C0 writes A (line Modified),
     C1 writes B (C0 invalidated, line pulled to C1 Modified), C0 writes A again
     (C1 invalidated)… each bounce ~40-100 ns of L3 snoop + transfer.
- Q: You suspect false sharing. How do you confirm it, and what are the fixes?
  A: Confirm with `perf c2c` (shows bounced lines + the addresses/instructions
     causing them), or simply benchmark with vs without padding — if padding
     speeds it up, it was false sharing. Fixes: pad each hot var to its own line,
     align (alignas(64) / ____cacheline_aligned), or restructure to SoA /
     thread-local storage. Portable: alignas(hardware_destructive_interference_size).
- Q: A periodic reader thread shares a line region with per-thread writer
     counters. Why does the reader cause little coherence traffic, and the writers
     a lot?
  A: The reader only reads, so its line copies sit in Shared state and generate
     no invalidations. Each writer must own its line exclusively (E/M) to write,
     so writers on a shared line keep invalidating each other. Fix: give each
     writer its own line and batch local updates, flushing every N iterations.
- Q: Why are naive Python false-sharing microbenchmarks misleading?
  A: Each `arr[i] += 1` costs ~100-300 ns of interpreter/ctypes dispatch, which
     dwarfs the tens-of-ns coherence penalty, so the ratio is buried in noise.
     You must prove it in C with `perf c2c`.

## Day 30 — Cache Coherence: MESI Protocol
- Q: Name the four MESI states and what each permits.
  A: Modified (sole owner, dirty — must write back before another core reads);
     Exclusive (sole owner, clean — can silently upgrade to Modified on write);
     Shared (multiple clean copies — must invalidate others before writing);
     Invalid (miss — fetch from memory or another cache).
- Q: What is the Exclusive-state optimisation and why does it mean single-threaded
     code pays zero coherence cost?
  A: A sole reader holds a line in Exclusive. On a write it upgrades E→M silently
     with NO bus traffic (no other core to invalidate). M→M and E→M are silent;
     only S→M needs a BusRdX to invalidate sharers. So uncontended code never
     pays coherence overhead — the cost only appears when a line is truly shared.
- Q: What is an invalidation storm and what pattern triggers it?
  A: Writing a line held Shared by N cores sends N invalidations; then all N miss
     on their next read → thundering herd to LLC/DRAM, saturating the bus. Classic
     trigger: a global flag written once but read by all threads. Fix: per-core
     flags or hierarchical notification so a write doesn't hit every core.
- Q: Snooping vs directory-based coherence — the tradeoff and what modern Intel
     does.
  A: Snooping broadcasts every transaction on a shared bus: simple, low latency
     for 2-8 cores, but O(N) traffic that doesn't scale. Directory-based tracks
     which caches hold each line and sends point-to-point messages: scales to
     100s-1000s of cores at higher base latency. Modern Intel is hybrid — a snoop
     filter in the LLC acts as a directory.

## Day 31 — Branch Prediction
- Q: What exactly happens on a branch misprediction and what does it cost?
  A: The CPU speculatively executed the wrong path, so it must flush the pipeline:
     squash all speculative work between Fetch and Retire, redirect the frontend
     to the correct target, and refill from scratch — ~15-20 cycles (~5-7 ns on a
     3 GHz core).
- Q: How does a 2-bit saturating counter work, and why does its hysteresis make
     sorted data so much faster to branch over?
  A: States 0=Strong-NT, 1=Weak-NT, 2=Weak-T, 3=Strong-T; predict taken if ≥2,
     taken → +1 (cap 3), not-taken → -1 (floor 0). Hysteresis means one anomaly
     doesn't flip the prediction — the counter must cross the midpoint. Sorted
     data gives long saturated runs (all-NT then all-T), so it mispredicts once at
     the transition instead of ~50% of the time.
- Q: What's the BTB for, and how do real CPUs push accuracy to 95-99%?
  A: The Branch Target Buffer caches branch-PC → predicted-target so the fetch
     unit can redirect before decode. Beyond simple counters, real CPUs use global
     history predictors (gshare / TAGE — tagged geometric history lengths) that
     combine the last N outcomes with the PC.
- Q: When are branchless techniques (CMOV, masks, LUTs) worth it, and what's the
     tradeoff?
  A: They always do more work per iteration (both paths computed / a mask blend)
     but carry zero misprediction risk. They win when branch predictability is
     below ~85%; above that, prediction is nearly free and branchless just adds
     work. Rule of thumb: hot-path miss rate > 5% → investigate, but measure first.

## Day 32 — Prefetching: Hiding Memory Latency
- Q: What patterns can hardware prefetchers handle, and what defeats them?
  A: Handles sequential streams (detected after 2-3 line accesses), small constant
     strides (up to ~2 KB on Intel), adjacent lines, and up to ~32 streams. Cannot
     handle random access, pointer chasing (next address is data-dependent), very
     large strides, or irregular strides — the next address must be predictable
     from the pattern alone.
- Q: When do you reach for software prefetch, and why is it non-blocking?
  A: When the pattern is predictable but too complex for HW — pointer chasing with
     lookahead, strides beyond ~2 KB, or to control pollution (PREFETCHNTA). It's
     non-blocking: __builtin_prefetch issues the request and the CPU keeps
     executing, so the fetch overlaps with useful work instead of stalling.
- Q: How do you choose prefetch distance, and what goes wrong if it's off?
  A: distance = ceil(memory_latency / loop_body_time) — e.g. 80 ns DRAM / 20 ns
     per iter → prefetch 4 iterations ahead. Too small: data hasn't arrived, you
     still stall. Too large: it's evicted before use, wasting bandwidth and cache.
     Distance depends on the target level (L2 ~5 ns vs DRAM ~80 ns).
- Q: Name two ways prefetching actively HURTS performance.
  A: (1) On random access the prefetches miss and pollute the cache, evicting
     useful data. (2) Aggressive prefetch causes conflict misses / bandwidth
     saturation — competing with demand loads, or aliasing (streams differing by
     a multiple of num_sets×line_size map to the same set, thrashing a set-assoc
     cache). Always profile LLC-load-misses before and after.

## Day 33 — Memory Ordering and Barriers
- Q: What is the store buffer and why is it the root cause of store-load
     reordering?
  A: It's a FIFO between the pipeline and L1. On a store, the value goes into the
     buffer and the CPU continues immediately without waiting for MESI to grant
     exclusive ownership (hiding 100+ ns). The store is invisible to other cores
     until it drains, but visible locally via store-to-load forwarding — so a
     later load to a different address can effectively pass the buffered store.
- Q: State the x86-64 TSO model — which single reordering does it allow?
  A: Total Store Order: stores are seen by other cores in program order (no
     store-store reorder), no load-load reorder, and loads aren't reordered with
     prior stores — EXCEPT the one allowed case: a load may pass a prior store to
     a DIFFERENT address (store-load). Same-address stores are always seen in
     order. This is why many lock-free patterns "just work" on x86.
- Q: Compiler barrier vs hardware barrier vs acquire/release — what does each
     cost and constrain?
  A: A compiler barrier (asm volatile("":::"memory")) stops only the optimiser,
     zero runtime cost, emits no instruction. A hardware fence (MFENCE/DMB) stops
     CPU reordering, ~10-30 ns. Acquire/release are one-way: load-acquire lets
     nothing float above it, store-release lets nothing sink below it; an
     acquire-release pair forms a happens-before edge and is cheaper than a full
     fence. You usually need both compiler and HW constraints; std::atomic gives both.
- Q: Why do Peterson's/Dekker's algorithms break on x86 despite TSO, and what
     fixes them?
  A: Store-load reordering lets each thread's load of the other's flag execute
     before its own flag store drains from the store buffer, so both see the
     other's flag as 0 and both enter the critical section. Fix: MFENCE between
     the flag store and the flag load to drain the buffer.

## Day 34 — Profiling with perf: Hardware Counters
- Q: How does perf read cache misses and branch mispredicts at near-zero overhead?
  A: It programs the CPU's PMU (performance monitoring unit) counters via the
     kernel perf_event subsystem. Fixed counters (cycles, instructions, ref-cycles)
     plus 4-8 programmable ones (cache-misses, branch-misses, LLC-load-misses,
     dTLB-misses…). Counting mode aggregates; sampling mode overflows a counter to
     fire a PMI that records IP/stack — statistical, <5% overhead.
- Q: What is IPC and how do you read it?
  A: Instructions per cycle. <0.5 severely memory-bound; 0.5-1.0 memory-bound or
     high mispredict (pointer chasing); 1.0-2.0 reasonable; >2.0 compute-bound and
     well-pipelined; >3.0 excellent (vectorised). OoO cores peak at 4-6. IPC < 1.0
     on a hot path is a red flag worth investigating.
- Q: Why are LLC misses called the #1 HFT killer, and how do you chase one down?
  A: Each LLC (last-level) miss goes to DRAM at ~200 cycles (~60-100 ns); just 2-3
     in a sub-microsecond path blow the latency budget. Diagnose: if LLC miss rate
     (LLC-load-misses / references) > 1-2%, run `perf record -e LLC-load-misses` +
     report to find the culprit lines, then fix via SoA, prefetch, smaller working
     set, or huge pages.
- Q: Why can a data-layout change beat an algorithmic one, and why must hot paths
     have zero context switches?
  A: AoS→SoA can give 5-7x at the SAME O(n) purely by improving cache-line
     utilisation — memory stalls dominate, not instruction count. Context switches
     are catastrophic (cache/TLB cold on return, scheduler jitter), so isolate
     cores (isolcpus), pin threads, and use SCHED_FIFO to keep the count at zero.
