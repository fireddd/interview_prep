# Pop Quiz — Operating Systems, Phase 4: Cache & CPU

> **The pre-interview gate.** Read each numbered question, answer it OUT LOUD
> from memory, THEN scroll to `# ANSWERS` at the bottom to check. Answers are
> deliberately separated so you can't peek. This is the **~90% core** — the
> points an interviewer actually asks — not every edge case. If you can answer
> all of a concept's questions, you own it; skip the lesson.
>
> Interactive (reveals one answer at a time, tracks what you've mastered):
> `python cross_curriculum/verbal_rehearsal/pop_quiz_runner.py --tech cache_hierarchy`

<!-- FORMAT: `## Concept — file` then numbered questions. All answers live under the
     `# ANSWERS` banner at the bottom, same `## Concept` + number. -->

## CPU Cache Hierarchy — `day_27_cache_hierarchy.py`
1. Name the levels of the cache hierarchy with their rough sizes and latencies (L1, L2, L3, DRAM).
2. Why is L1 split into separate instruction (L1i) and data (L1d) caches, while L2/L3 are unified?
3. Given a cache with S sets, E ways, and B-byte blocks — what's the capacity, and how is an address decomposed?
4. Direct-mapped vs set-associative vs fully-associative — the trade-offs of each?
5. Why is 8-way set-associative the practical "sweet spot" for L1d?
6. What is a conflict miss, and how does associativity affect it?
7. Why is sequential access dramatically faster than random access over the same array?
8. What is the one-line HFT design rule that falls out of all this for order-book data structures?

## Cache Lines — `day_28_cache_lines.py`
1. What is a cache line, and how big is it on x86-64 (vs Apple Silicon)? Why does the size matter?
2. Spatial vs temporal locality — define each with an example.
3. SoA vs AoS — why does SoA win when you scan a single field across many records? Give the efficiency ratio.
4. How does stride affect cache-line utilization? Give utilization for stride 1, stride 8 (doubles), stride 16.
5. What happens when a value straddles a cache-line boundary, and how do you prevent it?
6. When you read one byte, what actually gets fetched, and what's the implication for struct design?
7. Why do cache misses to DRAM cost ~200+ cycles, and what's the practical "keep hot data under X" rule?

## False Sharing — `day_29_false_sharing.py`
1. What is false sharing, and why does it degrade performance even though threads touch different variables?
2. Walk the MESI state transitions of two cores writing adjacent variables on the same line.
3. Roughly what does each cache-line "bounce" cost, and how bad can the throughput hit get?
4. How do you FIX false sharing? Name the three main approaches.
5. How do you DETECT false sharing? Name the best Linux tool.
6. What is `__cacheline_aligned` / `alignas(64)`, and what's the portable C++17 equivalent?
7. Give three concrete HFT places false sharing bites (per-thread structures).
8. For per-thread counters read by a monitor thread, why doesn't the reader cause invalidations?

## Cache Coherence & MESI — `day_30_cache_coherence.py`
1. Name the four MESI states and what each means.
2. Why is the Exclusive state a critical optimization — what does it save?
3. What is cache-line bouncing, and roughly what does each transfer cost (same-socket vs cross-socket NUMA)?
4. What is an invalidation storm? Give the classic "global flag" example.
5. Snooping vs directory-based coherence — the trade-off and when each is used.
6. Why do shared-WRITE patterns hurt so much more than shared-READ patterns?
7. What is the "publish once, read many" pattern and why does it stay cheap?
8. Give the approximate coherence cost model: L1 hit, L3 hit, cross-core, cross-socket, DRAM.

## Branch Prediction — `day_31_branch_prediction.py`
1. What is branch prediction, why does the CPU need it, and what does a misprediction cost?
2. Explain the sorted-vs-unsorted array example — why is sorted 3-6x faster for identical computation?
3. What is a 2-bit saturating counter, and why does it take two anomalies (not one) to flip a prediction?
4. What do the BTB and the PHT do, respectively?
5. What is speculative execution, and how does Spectre exploit it?
6. Name the main branchless-programming techniques (at least three).
7. When does branchless code WIN, and what does it always cost?
8. In an HFT tick-to-trade budget, why do mispredicts matter — put a number on it.

## Prefetching — `day_32_prefetching.py`
1. What is prefetching, and what problem does it solve (put a latency number on a DRAM miss)?
2. Hardware vs software prefetching — how does each work?
3. What access patterns can hardware prefetchers handle, and which do they FAIL on?
4. What is prefetch distance, and how do you compute the optimal value?
5. What goes wrong if the prefetch distance is too small? Too large?
6. How does the stride (IP-based) prefetcher decide what to prefetch?
7. Why does pointer chasing defeat prefetching, and what data-layout changes fix it?

## Memory Ordering & Barriers — `day_33_memory_ordering.py`
1. What is a store buffer, why does it exist, and what reordering does it cause?
2. x86 TSO vs ARM weak ordering — which of the four reorderings does each allow?
3. Which single reordering does x86 permit, and which algorithm famously needs a fence because of it?
4. Compiler barrier vs hardware barrier — what does each prevent, and do you need both?
5. Define acquire and release semantics as one-way barriers.
6. How does an acquire-release pair create a "happens-before" edge between two threads?
7. Why does lock-free code that "works on x86" often break on ARM?
8. What's the x86 instruction for a full fence, and roughly what does it cost?

## Profiling with perf — `day_34_profiling_perf.py`
1. What is perf, and what does it read to measure events at near-zero overhead?
2. `perf stat` (counting) vs `perf record`/`report` (sampling) — how does each work?
3. What is IPC, how is it computed, and what does IPC < 0.5 typically indicate?
4. Which counter is the "#1 killer" for HFT hot paths, and roughly what does that miss cost?
5. What does a high `dTLB-load-misses` count mean, and what's the fix?
6. What does a flame graph show, and what are you looking for in it?
7. Why are `context-switches` catastrophic for latency, and how do you eliminate them?

---

# ANSWERS

> Don't scroll here until you've answered out loud. Numbers match the questions above.

## CPU Cache Hierarchy
1. L1 (32-48 KB per core, split I/D, ~1 ns / 4-5 cycles), L2 (256 KB-1 MB per core, unified, ~4 ns / 12-14 cycles), L3/LLC (8-64 MB shared, ~10-40 ns / 30-70 cycles), DRAM (GB-scale, ~60-100 ns / 200+ cycles). An L1 hit is ~100x faster than a DRAM access.
2. The instruction-fetch unit and load/store unit run in parallel in a superscalar pipeline; a unified L1 would create a structural hazard (needing dual porting or a stall). Splitting removes the hazard and lets L1i optimize for sequential read-only access, L1d for random read/write + store forwarding. L2/below have lower bandwidth demand, so duplication isn't worth the die area.
3. Capacity = S × E × B. Address = `[ Tag | Set Index | Block Offset ]` where the offset is `log2(B)` bits, the set index is `log2(S)` bits, and the tag is the remaining high bits.
4. Direct-mapped (E=1): fastest lookup, but highest conflict-miss rate (two addresses mapping to one set thrash even with room elsewhere). Set-associative (E=2-16): balance — needs E parallel tag comparators. Fully-associative (S=1): lowest conflict misses (only capacity misses) but needs N comparators/CAM — only practical for tiny caches (TLBs, victim caches, store buffers).
5. 8-way nearly eliminates conflict misses for most workloads (rule of thumb: gains flatten past 8-way) while keeping lookup latency at ~4-5 cycles. More ways add latency, power, and area for diminishing returns.
6. A conflict miss is an eviction that happens because too many hot addresses map to the SAME set, even though the cache has free room in other sets. Higher associativity gives each set more ways, so more colliding addresses coexist without eviction.
7. Sequential access lets the hardware prefetcher detect the stride and pull lines in ahead of demand, and each 64-byte line serves ~8-16 consecutive elements. Random access defeats the prefetcher and uses only ~1/8 of each fetched line (~12.5% utilization).
8. Use contiguous arrays (not pointer-chased linked structures), pack hot fields, align to cache lines, and prefer struct-of-arrays over array-of-structs so single-field scans get full line utilization.

## Cache Lines
1. A cache line is the smallest unit of memory transfer between DRAM and cache — 64 bytes on x86-64 (128 bytes on Apple Silicon; HFT runs x86-64 so 64 is the interview answer). It's the same across L1/L2/L3. Knowing it lets you pack hot data into fewer lines, align structs to avoid straddling boundaries, and reason about false sharing.
2. Spatial locality: if you access address X you'll likely access X+1, X+2 soon (e.g., sequential array iteration) — one miss prefetches 64 useful bytes. Temporal locality: if you access X you'll likely access it again soon (e.g., a loop counter or hot config value) — the data stays resident between accesses.
3. AoS interleaves all fields of one record; scanning one field wastes bandwidth loading the others. SoA stores each field in its own array, so a single-field scan has perfect spatial locality. Cache-efficiency ratio is 1/F for AoS (F fields) vs 1.0 for SoA — e.g., an 8-field struct wastes 7/8 of each line in AoS.
4. Utilization = (elements used per line) / (elements per line). Stride 1: 100%. Stride 8 for 8-byte doubles (= 64 bytes) touches one element per line: 12.5%. Stride 16: one element per TWO lines: 6.25%. Larger strides fetch full lines to use a single element, evicting other useful data.
5. If a value crosses a 64-byte boundary the CPU must load BOTH lines, doubling the memory traffic for that access. Prevent it by aligning critical structs to cache-line boundaries (`alignas(64)` / `__attribute__((aligned(64)))`).
6. The entire aligned 64-byte line containing that byte is fetched. Implication: design structs so the whole 64 bytes is useful — pack hot fields together, keep a hot struct ≤ 64 bytes so one record fits per line, avoid padding waste.
7. A DRAM access must traverse the memory bus and controller while the core stalls; at ~60-100 ns and multi-GHz clocks that's 200+ cycles of doing nothing. Rule: keep the hot working set under L1 (~32 KB), or at least under L2 (~256 KB), and profile to confirm.

## False Sharing
1. Two threads on different cores write to different variables that happen to sit on the same 64-byte cache line. MESI treats the whole line as the coherence unit, so any write invalidates the entire line on the other core — the line "bounces" between cores on every write. The threads aren't logically sharing, but the hardware acts as if they are (hence "false"). Throughput can drop 10-50x.
2. Core 0 writes A → line goes Modified on Core 0. Core 1 writes B → Core 0's line goes Invalid, line transfers to Core 1 as Modified. Core 0 writes A → Core 1's line Invalid, transfers back to Core 0 Modified. It ping-pongs forever, each bounce an L3 snoop + data transfer.
3. Each bounce costs ~40-100 ns (L3 snoop + transfer), more cross-socket. In tight loops this can degrade throughput 10-50x.
4. (1) Padding — insert dummy bytes so each variable lands on its own line. (2) Alignment — `alignas(64)` / `__attribute__((aligned(64)))` forces each variable to a line boundary. (3) Restructuring — SoA with separately aligned arrays, or thread-local storage so each thread owns a cache-line-aligned copy.
5. Best tool: Linux `perf c2c` (cache-to-cache), which shows which lines bounce and which code addresses cause it. Also: `perf stat` cache-miss counters (unexpectedly high for data that should fit), Intel VTune Memory Access, and the benchmark test — add 64-byte padding and if it speeds up dramatically, it was false sharing.
6. `____cacheline_aligned` is a Linux-kernel macro expanding to `__attribute__((aligned(L1_CACHE_BYTES)))`; it forces a field/variable to start at a cache-line boundary. Use it for per-CPU counters, contended lock structs, hot per-thread data. Portable C++17 equivalent: `alignas(std::hardware_destructive_interference_size)` (typically 64).
7. Per-thread order counters / latency stats / sequence numbers packed in an array; lock-free queues where head and tail pointers share a line; SPSC ring-buffer writer/reader indices on the same line; per-strategy P&L accumulators; matching-engine per-thread fill counters.
8. A reader only READS, so its copy stays in the MESI Shared state — reads don't invalidate anyone. Each writer exclusively owns its own cache-line-aligned block (Modified/Exclusive), so writers never invalidate each other and the reader never triggers bounces.

## Cache Coherence & MESI
1. Modified (sole copy, dirty — differs from memory, must write back before others read). Exclusive (sole copy, clean — matches memory). Shared (multiple caches hold clean copies). Invalid (not present or invalidated — a miss).
2. Exclusive lets a core that is the sole reader upgrade E→M on a write with ZERO bus traffic (no invalidation needed, since no one else holds the line). This is why single-threaded code pays no coherence overhead.
3. When two+ cores repeatedly write the same line, ownership ping-pongs; each transfer needs an invalidation + data fetch. ~40-80 ns same-socket (L3), ~100-300 ns cross-socket NUMA. It can turn a 5 ns op into a 200 ns one (~40x).
4. Writing to a line held Shared by many cores forces invalidation messages to ALL of them; e.g., a single write to a global "shutdown" flag read by 63 other cores makes all 63 process the invalidation and then miss on their next read — bus saturation plus a thundering herd back to memory/LLC. Fix: per-core flags or hierarchical notification.
5. Snooping: every cache listens on a shared bus; simple and low-latency for few cores but O(N) broadcast traffic that doesn't scale past ~8 cores. Directory: a central/distributed directory tracks which caches hold each line and sends point-to-point messages; scales to hundreds/thousands of cores at the cost of directory-lookup latency. Modern Intel uses a hybrid (snoop filter in the LLC acting as a directory).
6. Shared reads keep the line in Shared state — all cores read from local cache with no coherence traffic. Every shared write must acquire exclusive ownership (BusRdX), invalidating all other copies; if multiple cores write the same line, ownership bounces (O(N²) traffic). Even 1% writes degrades performance measurably.
7. One core prepares data (writes on its own core), then publishes via a single atomic flag; all other cores only READ the shared data, so its lines stay in Shared state with no invalidations. Writer never mutates in place while readers are active.
8. L1 hit ~1-4 ns; L2 ~5-12 ns; L3/LLC ~20-40 ns; cross-core same socket ~40-80 ns; cross-socket NUMA ~100-300 ns; DRAM ~60-120 ns. Cache-line bouncing turns ~1 ns ops into 100 ns+ ops.

## Branch Prediction
1. The CPU guesses a conditional branch's outcome before the condition resolves, so a deep (14-20 stage) pipeline can keep fetching/executing speculatively instead of stalling. A misprediction triggers a pipeline flush discarding ~15-20 cycles (~5-7 ns on a 3 GHz core). In tight loops mispredicts can cost 5-10x throughput.
2. Summing elements > 128: SORTED makes the branch always-not-taken then always-taken — the predictor learns it almost perfectly (one mispredict at the transition). UNSORTED makes the branch ~50/50 random — the predictor mispredicts ~50% of the time. Same computation, but sorted runs 3-6x faster purely from prediction accuracy.
3. A 2-bit counter with states strongly/weakly not-taken and weakly/strongly taken; taken increments (saturating at 3), not-taken decrements (floor 0), and it predicts taken when in the upper half. One anomaly only nudges the counter, it doesn't cross the midpoint — so a single outlier in a long run of same-direction branches doesn't flip the prediction.
4. The BTB (Branch Target Buffer) caches branch-address → predicted-target so the fetch unit can redirect without waiting for decode. The PHT (Pattern History Table) holds the 2-bit counters indexed by PC (and global history in gshare/TAGE) that predict taken/not-taken.
5. After predicting, the CPU immediately fetches/decodes/executes down the predicted path, holding results in the reorder buffer and only committing them at retire; wrong predictions are squashed (flush). Spectre abuses this: speculative memory accesses on a wrong path leave observable traces in the cache, which an attacker times to leak data.
6. Conditional moves (CMOV — compiler executes both, selects result); arithmetic masks (`mask = -(cond)`, blend with AND/OR); lookup tables (`table[cond]`); and math tricks (branchless abs/min/max via XOR and shifts).
7. Branchless wins when branch predictability is low (< ~85% accuracy), because it avoids the catastrophic mispredict cost. It always costs more work per iteration (both paths computed) — a bad trade when the branch is highly predictable.
8. Tick-to-trade is ~1-5 µs; each mispredict is ~15-20 ns and a hot path may have 50-200 branches. If predictability drops from 99% to 90%, e.g. 10 flushes × 17 ns ≈ 170 ns — that's 3-17% of the entire latency budget wasted.

## Prefetching
1. Prefetching fetches data into cache BEFORE the CPU needs it, overlapping memory latency with computation. An LLC miss to DRAM costs ~60-100 ns — enough for a 4 GHz core to waste 240-400 cycles doing nothing.
2. Hardware prefetching: the CPU's prefetchers detect access patterns (sequential streams, constant strides) and issue prefetch requests automatically. Software prefetching: the programmer inserts explicit hints (`__builtin_prefetch`, `PREFETCHT0/1/2/NTA` on x86) for the addresses it will need.
3. Handles: sequential access (stride = 1 line = 64 B), small constant strides (up to ~2 KB on Intel), and up to ~32 simultaneous streams. FAILS on: random access, pointer chasing (next address is data-dependent), very large strides beyond the tracking window, and irregular/non-constant strides.
4. Prefetch distance is how many iterations ahead you prefetch: `distance = ceil(memory_latency / loop_body_time)`. E.g., 80 ns DRAM latency and 20 ns per iteration → prefetch 4 ahead.
5. Too small: the data hasn't arrived when the CPU needs it, so the stall remains. Too large: the prefetched line may be evicted before use, wasting cache space and memory bandwidth.
6. The stride prefetcher tracks the instruction pointer (IP) of each load, records the delta between consecutive addresses from that IP, and once the delta is constant for a couple of accesses it issues prefetches at that stride ahead.
7. In pointer chasing the next address depends on data you must first load, so there's no pattern to predict — the prefetcher can't run ahead. Fixes: convert linked lists to flat arrays with indices, AoS→SoA for column scans, and hash tables to open addressing with linear probing so the next address is computable.

## Memory Ordering & Barriers
1. A store buffer is a small FIFO between the pipeline and L1. On a store, the value goes into the buffer and the CPU continues immediately without waiting for MESI to grant exclusive ownership (hiding 100+ ns store-miss latency). Until it drains, the store is invisible to other cores (though visible locally via store-to-load forwarding) — this is the root of store-load reordering.
2. x86-64 TSO allows only Store-Load reordering; Store-Store, Load-Load, and Load-Store are forbidden (stores are totally ordered — hence "TSO"). ARM/POWER (weak) permit all four: Store-Store, Store-Load, Load-Load, Load-Store.
3. x86 permits Store-Load: a younger load (to a different address) can complete before an older store drains from the store buffer. Dekker's algorithm (and seqlocks) need an MFENCE/LOCK because of exactly this.
4. A compiler barrier (`asm volatile("" ::: "memory")`, `atomic_signal_fence`) stops the COMPILER from reordering across it — zero runtime cost, no CPU fence emitted. A hardware barrier (MFENCE on x86, DMB on ARM) stops the CPU from reordering — real runtime cost. You need both; a hardware barrier usually implies a compiler barrier, but not vice versa.
5. Acquire (on a load): nothing after it can move before it — a one-way "downward" barrier (nothing floats up past it). Release (on a store): nothing before it can move after it — a one-way "upward" barrier (nothing floats down past it).
6. If thread A does its writes then a release-store on a flag, and thread B does an acquire-load of that flag then reads, then once B observes the released value, all of A's pre-release writes are guaranteed visible to B's post-acquire reads — a happens-before edge. It's cheaper than a full fence because it still allows reordering in the unrestricted direction.
7. x86 TSO gives you no store-store/load-load/load-store reordering "for free," so missing barriers go unnoticed. ARM's weak model permits all four reorderings, so the same lock-free code without explicit acquire/release or DMB barriers corrupts data (e.g., the order book) on ARM.
8. MFENCE (or any LOCK-prefixed instruction) is the full fence; it costs ~20-30 ns — still cheaper than a mutex. On x86, acquire and release loads/stores are essentially free; only the store-load (SeqCst) case needs the fence.

## Profiling with perf
1. perf is the Linux profiler that reads hardware Performance Monitoring Unit (PMU) counters — physical CPU registers that count events (cache misses, branch mispredicts, retired instructions) at essentially zero overhead. You can't optimize what you can't measure.
2. `perf stat` (counting): programs PMU counters to tally totals over the whole run (cycles, instructions, cache-misses, branch-misses, etc.). `perf record`/`report` (sampling): sets a counter to overflow every N events; on overflow an interrupt records IP/PID/timestamp/callchain to `perf.data`, which `perf report` attributes back to functions/lines.
3. IPC = instructions / cycles — how well the pipeline is utilized. IPC < 0.5 means severely memory-bound (waiting on DRAM), pointing at data-layout/prefetching/locality fixes; 1.0-2.0 is reasonable, > 2.0 is CPU-bound and well-pipelined.
4. `LLC-load-misses` — a last-level cache miss goes to DRAM at ~200 cycles (~60-100 ns), the #1 killer in HFT hot paths.
5. High `dTLB-load-misses` means the virtual→physical translation isn't cached, forcing a page-table walk (7-100+ cycles) per miss. Fix: huge pages (2 MB or 1 GB) so fewer TLB entries cover the working set.
6. A flame graph shows the call stack (y-axis = depth) with each frame's width proportional to the fraction of samples spent there. Look for wide AND deep frames — those are the hottest optimization targets.
7. Involuntary preemptions blow the cache/TLB and add unpredictable microsecond-scale stalls, wrecking tail latency. Eliminate with `isolcpus` (isolate cores), `SCHED_FIFO` real-time scheduling, and CPU pinning so the hot thread is never preempted.
