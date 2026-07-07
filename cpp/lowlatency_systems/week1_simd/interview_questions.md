# Interview Questions — week1_simd

_Low-latency systems curriculum (C++). Firm-attributed questions on SIMD and
vectorization. Days 01–03 build everything referenced here: auto-vectorization
and its verification, NEON/AVX2 intrinsics (dot product, min/max scan, byte
scanning with the movemask/shrn idioms), and the roofline/arithmetic-intensity
discipline for predicting when SIMD is pointless._

## Auto-vectorization (Day 01)

- "You claim your parser loop is vectorized. Prove it without running it." — HRT (Day 01; `-Rpass=loop-vectorize`, `-fopt-info-vec`, or reading `fmla v0.4s`/`vfmadd ymm` vs scalar `fmadd s0` on Godbolt)
- "Why does `float s = 0; for (...) s += a[i];` not vectorize at -O3, and give me two fixes with their trade-offs." — Jane Street (Day 01; FP non-associativity; K accumulators = scoped rounding change, `-ffast-math` = global license including FTZ and NaN games)
- "What does `__restrict` promise, what does the compiler do differently, and what happens when someone passes overlapping pointers?" — Citadel (Day 01; no-alias contract; drops runtime overlap checks / enables reordering; UB — silently wrong lanes)
- "Here's a prefix sum. The profiler says it's your hot loop. Vectorize it." — Optiver (Day 01; trick question — loop-carried dependence; discuss log-depth parallel scan as the real restructure, or eliminate the scan)
- "Your colleague's change made a loop 4x slower and the only diff is a new `if` referencing `out[i-1]`. Explain." — Jump Trading (Day 01; introduced a loop-carried dependence; vectorizer bails, chain serializes at FP latency)
- "Someone flips on `-ffast-math` and a strategy that matched the backtest to the tick now diverges live. Name three distinct things that flag changed and say which one most likely bit you." — DRW (Day 01; reassociation of reductions, denormals→0 (FTZ/DAZ), and NaN/Inf assumptions dropped — it's global; the reassociated running sum is the usual culprit, and it's why you scope with K accumulators instead)
- "clang reports `vectorization width: 4, interleaved count: 2` on your reduction. What does the interleave factor buy you that width alone doesn't, and why 2?" — Jump Trading (Day 01; width fills lanes, interleave issues 2 independent vector chains per iteration to hide the ~3-4 cycle FMA latency — a superscalar unroll; the number is the compiler's guess at latency/throughput of the FMA port)
- "Do `vld1q_f32` / `_mm256_loadu_ps` actually care about 16/32-byte alignment on a modern core, and where does misalignment still cost you real cycles?" — SIG (Day 01; unaligned loads are ~free until they straddle a cache line or page boundary — then it's a split load / extra access; alignment matters most for streaming stores and to keep hot arrays off line splits, not for load legality)

## Intrinsics (Day 02)

- "Write a NEON (or AVX2) dot product on the whiteboard. Where does the horizontal add go and why?" — Five Rings Capital (Day 02; lane accumulators in the loop, one `vaddvq_f32`/shuffle-reduce after — horizontal ops are serial and expensive)
- "ARM has no PMOVMSKB. Find the first SOH byte in a FIX message 16 bytes at a time anyway." — Headlands Technologies (Day 02; `vceqq_u8` + `vshrn_n_u16(...,4)` nibble mask + `ctz >> 2`)
- "Your SIMD dot product disagrees with the scalar one in the 6th digit and a test fails. Walk me through your fix." — Two Sigma (Day 02; reassociation; tolerance against a double reference, or integer ticks where exactness is contractual — never 'just relax the test' without bounding)
- "Design the hot loop of an ITCH/FIX tokenizer. What's SIMD, what's scalar, and where's the tail handled?" — Jump Trading (Day 02; block compare + mask scan, scalar remainder, and field dispatch stays scalar)
- "Port this AVX2 kernel to Apple Silicon. What changes, what doesn't?" — Quadeye (Day 02; 256→128-bit width, movemask→shrn idiom, FMA and min/max map 1:1, loop structure identical)
- "One NEON register gives you 4 lane accumulators. With FMA latency ~4 cycles and throughput ~1/cycle, is 4 enough to saturate the FMA unit in your dot product? How many do you actually need?" — Jane Street (Day 02; no — you need ≥ latency×throughput ≈ 4 *independent chains beyond the lane parallelism*; unroll to 2-4 vector accumulators so the pipeline never stalls waiting on one chain — throughput-bound, not latency-bound)
- "Every kernel here ends with a scalar tail for `n % width`. AVX-512 lets you delete that tail entirely — how, and why can't NEON or AVX2 do the same?" — Two Sigma (Day 02; masked loads/stores with a computed lane mask (`_mm512_mask*`) process the remainder in one masked vector op; pre-AVX-512 has no per-lane load mask, so you either scalar-tail or over-read into a guard region)
- "Your order book row is a struct `{price, size, flags}` in an array. Why does that cap the throughput of a SIMD dot product over prices, and what's the layout fix?" — Optiver (Day 02; AoS forces a strided gather to collect prices — one line per element, wasted bytes; go SoA (parallel price[]/size[] arrays) so prices are contiguous and `vld1q`/`loadu` streams them)

## When SIMD fails (Day 03)

- "I hand you a loop and a machine spec. Decide in 30 seconds whether vectorizing is worth a day of work." — Jane Street (Day 03; arithmetic intensity vs ridge point = peak FLOPs / peak bandwidth; below the ridge → memory-bound → no)
- "Your SIMD rewrite of a 500 MB streaming transform shows 1.02x. Why, and what WOULD speed it up?" — Citadel (Day 03; DRAM-bound; fuse passes to raise intensity, shrink element types, cache-block, or accept it)
- "How do you vectorize `if (x > k) a else b` per element, and when is that a pessimization?" — Optiver (Day 03; compare mask + blend both sides; loses when the scalar branch predicts ~perfectly or one side is expensive)
- "The hot loop is `sum += table[idx[i]]` with random idx. Your junior wants to use gather intrinsics. Adjudicate." — HRT (Day 03; NEON has no gather, AVX2's is one line per lane; the miss stream is the bound — fix layout: sort/bucket indices, SoA, pre-permute)
- "Early-exit search: when does the 16-wide version lose to the byte loop?" — DRW (Day 03; when hits land in the first block or n is tiny — fixed block cost vs a couple of predictable compares; know the hit distribution)
- "The gather has a nastier cousin: a histogram `hist[idx[i]]++` in the hot loop. Why is scatter even worse than gather, and what silently breaks if two lanes target the same bucket?" — Tower Research (Day 03; scatter is read-modify-write so it's gather+store traffic AND has conflict hazards — same-bucket lanes drop updates without hardware conflict detection (AVX-512CD `vpconflict`); fix with privatized per-lane histograms reduced at the end, or scalar it)
- "Why can dropping into an AVX-512 kernel make the WHOLE core slower for microseconds *after* the vector region ends? Name the mechanism and how you'd detect it." — Point72 (Day 03; license-based frequency downclocking — heavy 512-bit ops raise the voltage/frequency license, the core drops clock and takes ~10s of µs to ramp back, penalizing nearby scalar code; detect via per-core `MSR`/`turbostat` frequency and `perf` core-cycles vs ref-cycles — often net-negative in a mostly-scalar hot path)
- "You measured 40 GB/s on a box the datasheet rates at 100 GB/s and concluded your streaming kernel is compute-bound. Why is that conclusion probably wrong?" — Flow Traders (Day 03; datasheet peak is unachievable — a single core rarely saturates the bus, and stores incur read-for-ownership traffic (or need non-temporal stores to skip it); compare against *measured* STREAM bandwidth, not the spec, before ruling out memory-bound)
