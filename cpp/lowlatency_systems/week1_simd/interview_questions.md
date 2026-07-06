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

## Intrinsics (Day 02)

- "Write a NEON (or AVX2) dot product on the whiteboard. Where does the horizontal add go and why?" — Five Rings Capital (Day 02; lane accumulators in the loop, one `vaddvq_f32`/shuffle-reduce after — horizontal ops are serial and expensive)
- "ARM has no PMOVMSKB. Find the first SOH byte in a FIX message 16 bytes at a time anyway." — Headlands Technologies (Day 02; `vceqq_u8` + `vshrn_n_u16(...,4)` nibble mask + `ctz >> 2`)
- "Your SIMD dot product disagrees with the scalar one in the 6th digit and a test fails. Walk me through your fix." — Two Sigma (Day 02; reassociation; tolerance against a double reference, or integer ticks where exactness is contractual — never 'just relax the test' without bounding)
- "Design the hot loop of an ITCH/FIX tokenizer. What's SIMD, what's scalar, and where's the tail handled?" — Jump Trading (Day 02; block compare + mask scan, scalar remainder, and field dispatch stays scalar)
- "Port this AVX2 kernel to Apple Silicon. What changes, what doesn't?" — Quadeye (Day 02; 256→128-bit width, movemask→shrn idiom, FMA and min/max map 1:1, loop structure identical)

## When SIMD fails (Day 03)

- "I hand you a loop and a machine spec. Decide in 30 seconds whether vectorizing is worth a day of work." — Jane Street (Day 03; arithmetic intensity vs ridge point = peak FLOPs / peak bandwidth; below the ridge → memory-bound → no)
- "Your SIMD rewrite of a 500 MB streaming transform shows 1.02x. Why, and what WOULD speed it up?" — Citadel (Day 03; DRAM-bound; fuse passes to raise intensity, shrink element types, cache-block, or accept it)
- "How do you vectorize `if (x > k) a else b` per element, and when is that a pessimization?" — Optiver (Day 03; compare mask + blend both sides; loses when the scalar branch predicts ~perfectly or one side is expensive)
- "The hot loop is `sum += table[idx[i]]` with random idx. Your junior wants to use gather intrinsics. Adjudicate." — HRT (Day 03; NEON has no gather, AVX2's is one line per lane; the miss stream is the bound — fix layout: sort/bucket indices, SoA, pre-permute)
- "Early-exit search: when does the 16-wide version lose to the byte loop?" — DRW (Day 03; when hits land in the first block or n is tiny — fixed block cost vs a couple of predictable compares; know the hit distribution)
