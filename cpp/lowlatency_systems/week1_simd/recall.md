# Recall — Low-Latency Week 1: SIMD

> Active-recall deck. Cover the answer, retrieve OUT LOUD, then reveal and grade.
> Drive with `cross_curriculum/verbal_rehearsal/recall_runner.py --track cpp/lowlatency_systems/week1_simd`.

## Day 01 — Auto-Vectorization
- Q: What is auto-vectorization, and how do you PROVE a loop vectorized instead of assuming?
  A: The compiler proves a loop's iterations are independent, then rewrites it to
     process a whole SIMD register per iteration plus a scalar tail. Prove it with
     `-Rpass=loop-vectorize` / `-Rpass-missed` (clang) or `-fopt-info-vec` (gcc),
     or read the asm: arm64 `fmla v0.4s` (4 floats) and q-registers = vector,
     `fmadd s0` (single lane) = scalar. Never "I used -O3 and hoped."

- Q: Why won't the compiler vectorize `s += a[i]` for floats, and what is the fix?
  A: It's a serial reduction chain through one accumulator, and FP addition is not
     associative, so without -ffast-math the compiler must preserve the exact
     order — it can't split into partial sums. Fix: write K explicit accumulators
     (e.g. 4 independent chains) yourself, which is vectorizable AND superscalar-
     friendly, accepting a bounded rounding-order change you scope to that loop.

- Q: Name the three classic vectorization blockers.
  A: (1) Loop-carried dependence — out[i] depends on out[i-1] (prefix scan);
     genuinely serial, no legal transform. (2) FP reduction order — non-
     associativity forces the compiler to keep a single serial chain. (3)
     Possible aliasing — if two pointers might overlap, reordering loads/stores is
     unsound; the compiler adds a runtime overlap check + two versions, or gives up.

- Q: What does __restrict promise, and what happens if you lie?
  A: It promises the pointers never alias (no overlap through them), letting the
     compiler skip the runtime overlap check and vectorize freely. If they DO
     overlap it is undefined behavior — silently wrong results, not a diagnostic.

- Q: Why do multiple accumulators help even WITHOUT SIMD?
  A: Independent accumulator chains fill a superscalar pipeline — they hide the
     3-4 cycle FP-add latency because the next add doesn't wait on the previous
     one. A single chain serializes at that latency regardless of how wide the machine is.

## Day 02 — SIMD Intrinsics (NEON / AVX2)
- Q: What is the common shape of a SIMD reduction kernel across NEON and AVX2?
  A: A lane-parallel loop keeps K independent partial sums in the register lanes
     (NEON 128-bit = 4 floats, AVX2 256-bit = 8), does ONE horizontal reduce at
     the very end (vaddvq_f32 / the shuffle-add cascade), and a scalar tail for
     n % width. Horizontal ops are slow, so you hoist them out of the loop.

- Q: On arm64 there is no PMOVMSKB — how do you find a matching byte 16-at-a-time?
  A: vceqq_u8 compares 16 bytes giving 0xFF/0x00 per byte. Then the SHRN nibble-
     mask trick: reinterpret the 16 compare bytes as 8 u16, vshrn_n_u16(x, 4)
     narrows each to 4 bits, yielding a 64-bit value with 4 bits per original
     byte. __builtin_ctzll(mask) >> 2 is the index of the first match. (x86 has
     the real _mm256_movemask_epi8 → 1 bit/byte.)

- Q: Which SIMD asserts may be exact and which need a tolerance, and why?
  A: Min/max scans and byte-find positions are EXACT — no arithmetic rounding —
     so assert equality. A dot product reassociates the FP additions across lanes,
     so it differs from the scalar order in the low bits; assert against a
     double-precision reference within a relative tolerance, or use integer ticks
     when exactness is contractual.

- Q: Why does HFT care about this specific set of kernels?
  A: Feed handlers parse millions of messages/s (byte-scan kernel), strategies are
     dot products over books and signals, and risk checks are min/max scans.
     Getting 16 bytes or 4-8 floats per instruction instead of one element per
     loop is table stakes for the "make this parser/pricer faster" interview.

## Day 03 — When SIMD Does Not Help
- Q: What is arithmetic intensity and how does it predict whether SIMD helps?
  A: Intensity = useful ops (FLOPs) per byte moved from memory. A machine has a
     peak compute rate and a peak memory bandwidth; below the roofline "ridge
     point" a kernel is MEMORY-BOUND — cores idle waiting on DRAM, so making the
     arithmetic 4x faster changes nothing. Compute intensity FIRST, before writing
     intrinsics (a streaming add is ~0.08 FLOP/byte → ~1x from SIMD).

- Q: Why can a dot product look compute-bound in one demo and memory-bound in another?
  A: The dot product streams 8 bytes to do 2 FLOPs (intensity 0.25 — inherently
     memory-bound), but a few-million-float array partially fits in large caches,
     so it looks compute-bound. Blow past the cache onto a DRAM-sized working set
     and SIMD's advantage collapses because bandwidth, not the ALU, is the wall.

- Q: SIMD has no per-lane branching — how does it handle if/else, and when does that lose?
  A: It computes BOTH sides for all lanes and blends (vbslq / _mm256_blendv). That
     beats a scalar branch that MISPREDICTS (~15-20 cycle flushes on random data),
     but it loses to scalar code that can EXIT EARLY — a search that usually hits
     in the first block: SIMD commits to a whole 16-byte block of fixed cost
     before it can even ask. Vectorizing a search is a bet on the hit distribution.

- Q: Why do random gathers (b[idx[i]]) defeat vector loads, and what is the real fix?
  A: Vector loads want contiguous lanes; NEON has no gather (you insert lane by
     lane = serial loads in vector costume) and AVX2's vgatherdps still issues one
     cache-line access per lane. Each random index drags a 64-byte line to use 4
     bytes — intensity collapses ~16x and the bottleneck is the memory system's
     independent-miss rate, which SIMD doesn't raise. Fix the LAYOUT (sort by
     index, SoA, pre-permute), not the instructions.
