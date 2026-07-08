#include <cassert>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

#if defined(__aarch64__)
#include <arm_neon.h>
#elif defined(__AVX2__)
#include <immintrin.h>
#endif

/*
Day 03: When SIMD Does NOT Help
===============================

Day 02's kernels got 3-9x. An engineer who thinks SIMD is a universal 4-8x is
more dangerous than one who never uses it, because they will burn a week
vectorizing a loop that cannot go faster. The discipline for predicting this
is ARITHMETIC INTENSITY (the roofline model): intensity = useful FLOPs (or
ops) per byte moved from memory. A machine has a peak compute rate and a peak
memory bandwidth; a kernel whose intensity is below the "ridge point" is
MEMORY-BOUND -- the cores idle waiting for DRAM, and making the arithmetic 4x
faster changes nothing because arithmetic was never the constraint. A dot
product streams 8 bytes to do 2 FLOPs (intensity 0.25); it only looked
compute-bound in day 02 because 4M floats partially fit in this chip's large
caches. Blow past the cache and SIMD's advantage collapses -- demo 1 measures
exactly that on a 256 MiB working set.

The second failure mode is CONTROL FLOW. SIMD has no per-lane branching: to
vectorize a branchy loop you compute BOTH sides for all lanes and blend
(vbslq/_mm256_blendv). That is profitable when the scalar branch mispredicts
(random data: ~15-20 cycle flushes), but when the scalar code can EXIT EARLY
-- a search that usually hits in the first few elements -- SIMD commits to a
whole 16-byte block before it can even ask. Demo 2 measures it honestly: a
hit inside the first block collapses the gain toward parity (the block's
fixed cost eats most of the win -- rerun it a few times and watch the early
ratio wobble around 1-2x while the late hit sits solidly at 10x+). The
vectorization decision is a bet on your hit DISTRIBUTION, and the degenerate
case (tiny n, hit at element 0-2) is all fixed overhead.

The third failure mode is the GATHER: b[idx[i]] with random indices. Vector
loads want CONTIGUOUS lanes; NEON has no gather instruction at all (you insert
lane by lane -- serial loads wearing a vector costume), and AVX2's vgatherdps
issues one cache-line access per lane anyway, so on random indices it is
rarely faster than scalar. Each random access touches a new cache line: you
move 64 bytes to use 4, intensity collapses 16x, and the bottleneck is the
memory system's ability to serve independent misses, which SIMD does not
increase. If your data layout forces gathers, the fix is the LAYOUT (sort by
index, SoA, pre-permute) -- not wider registers.

What you will be able to do after this lesson:
    - Compute a kernel's arithmetic intensity and call memory-bound vs
      compute-bound BEFORE writing intrinsics.
    - Explain branch elimination by blending, and when early-exit beats it.
    - Explain why gathers defeat SIMD and answer with a layout change.

Interview checkpoints:
    - "Would you vectorize this loop?" (first question back: bytes moved per
      op, and does it fit in cache? Intensity below the ridge -> no point)
    - "Your SIMD memcpy-like kernel shows no speedup on big buffers -- why?"
      (DRAM bandwidth-bound; scalar already saturates it)
    - "How does SIMD handle if/else?" (mask + blend both sides; costs both
      branches always -- a win only against mispredicting branches)
    - "b[idx[i]] is your hot loop. SIMD?" (no gather on NEON, slow gather on
      AVX2; restructure the data instead)
*/


namespace curriculum {

using clock_type = std::chrono::steady_clock;

template <class F>
long long time_us(F&& f) {
    const auto t0 = clock_type::now();
    f();
    const auto t1 = clock_type::now();
    return std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0)
        .count();
}

// ===========================================================================
// Demo 1: a memory-bound kernel -- out[i] = a[i] + b[i] on 256 MiB.
// Intensity: 1 add per 12 bytes moved (load a, load b, store out) = 0.08
// FLOP/byte. DRAM cannot feed either version fast enough to matter.
// ===========================================================================
void add_scalar(const float* a, const float* b, float* out, std::size_t n) {
    for (std::size_t i = 0; i < n; ++i) out[i] = a[i] + b[i];
}

#if defined(__aarch64__)
void add_simd(const float* a, const float* b, float* out, std::size_t n) {
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4)
        vst1q_f32(out + i, vaddq_f32(vld1q_f32(a + i), vld1q_f32(b + i)));
    for (; i < n; ++i) out[i] = a[i] + b[i];
}
#elif defined(__AVX2__)
void add_simd(const float* a, const float* b, float* out, std::size_t n) {
    std::size_t i = 0;
    for (; i + 8 <= n; i += 8)
        _mm256_storeu_ps(out + i, _mm256_add_ps(_mm256_loadu_ps(a + i),
                                                _mm256_loadu_ps(b + i)));
    for (; i < n; ++i) out[i] = a[i] + b[i];
}
#else
void add_simd(const float* a, const float* b, float* out, std::size_t n) {
    add_scalar(a, b, out, n);
}
#endif

void demo_memory_bound() {
    std::cout << "Demo 1: memory-bound add on a 256 MiB working set\n";
    constexpr std::size_t n = 22'000'000;             // 3 x 88 MB streams
    std::vector<float> a(n, 1.5f), b(n), out1(n), out2(n);
    for (std::size_t i = 0; i < n; ++i) b[i] = static_cast<float>(i % 7);

    // Touch once so timings measure streaming, not first-fault page zeroing.
    add_scalar(a.data(), b.data(), out1.data(), n);
    add_simd(a.data(), b.data(), out2.data(), n);

    const long long us_s =
        time_us([&] { add_scalar(a.data(), b.data(), out1.data(), n); });
    const long long us_v =
        time_us([&] { add_simd(a.data(), b.data(), out2.data(), n); });

    for (std::size_t i : {std::size_t{1}, n / 3, n - 1})
        assert(out1[i] == out2[i] && out1[i] == a[i] + b[i]);

    const double ratio = us_v ? static_cast<double>(us_s) / us_v : 0;
    const double gbps =
        (3.0 * n * sizeof(float)) / (static_cast<double>(us_v) * 1e-6) / 1e9;
    std::cout << "  scalar: " << us_s << " us, SIMD: " << us_v << " us -> "
              << ratio << "x (~1x expected: both saturate DRAM)\n"
              << "  streaming rate ~" << static_cast<long long>(gbps)
              << " GB/s; intensity = 1 add / 12 bytes = 0.08 FLOP/byte,\n"
              << "  far below any ridge point -- bandwidth is the wall, and\n"
              << "  wider ALUs don't widen the memory bus\n";
}

// ===========================================================================
// Demo 2: early exit vs block processing. Find the first byte > threshold.
// Scalar inspects one byte and can leave immediately; SIMD commits to a
// 16-byte block before it can even ask. Early hit -> the SIMD advantage
// evaporates to ~1x (its fixed block cost ~= the scalar's few compares).
// ===========================================================================
std::size_t first_above_scalar(const std::uint8_t* p, std::size_t n,
                               std::uint8_t thr) {
    for (std::size_t i = 0; i < n; ++i)
        if (p[i] > thr) return i;
    return n;
}

#if defined(__aarch64__)
std::size_t first_above_simd(const std::uint8_t* p, std::size_t n,
                             std::uint8_t thr) {
    const uint8x16_t vthr = vdupq_n_u8(thr);
    std::size_t i = 0;
    for (; i + 16 <= n; i += 16) {
        const uint8x16_t gt = vcgtq_u8(vld1q_u8(p + i), vthr);
        const std::uint64_t mask = vget_lane_u64(
            vreinterpret_u64_u8(vshrn_n_u16(vreinterpretq_u16_u8(gt), 4)), 0);
        if (mask != 0)
            return i + (static_cast<std::size_t>(__builtin_ctzll(mask)) >> 2);
    }
    for (; i < n; ++i)
        if (p[i] > thr) return i;
    return n;
}
#elif defined(__AVX2__)
std::size_t first_above_simd(const std::uint8_t* p, std::size_t n,
                             std::uint8_t thr) {
    // Unsigned byte compare via max: (max(x, thr) == x) && (x != thr).
    // Simpler standard trick: x > thr  <=>  max(x, thr+1) == x  (thr < 255).
    const __m256i vthr1 = _mm256_set1_epi8(static_cast<char>(thr + 1));
    std::size_t i = 0;
    for (; i + 32 <= n; i += 32) {
        const __m256i x =
            _mm256_loadu_si256(reinterpret_cast<const __m256i*>(p + i));
        const __m256i geq = _mm256_cmpeq_epi8(_mm256_max_epu8(x, vthr1), x);
        const std::uint32_t mask =
            static_cast<std::uint32_t>(_mm256_movemask_epi8(geq));
        if (mask != 0) return i + static_cast<std::size_t>(__builtin_ctz(mask));
    }
    for (; i < n; ++i)
        if (p[i] > thr) return i;
    return n;
}
#else
std::size_t first_above_simd(const std::uint8_t* p, std::size_t n,
                             std::uint8_t thr) {
    return first_above_scalar(p, n, thr);
}
#endif

void demo_early_exit() {
    std::cout << "Demo 2: early-exit search -- hit position decides the winner\n";
    constexpr std::size_t n = 1u << 20;               // 1 MiB
    std::vector<std::uint8_t> buf(n, 10);             // all below threshold

    auto race = [&](std::size_t hit_pos, int reps, const char* label) {
        buf[hit_pos] = 200;                           // the needle
        // Repeat the search so short searches are measurable; reps scale
        // inversely with the expected scan length.
        std::size_t rs = 0, rv = 0;
        const long long us_s = time_us([&] {
            for (int r = 0; r < reps; ++r)
                rs += first_above_scalar(buf.data(), n, 100);
        });
        const long long us_v = time_us([&] {
            for (int r = 0; r < reps; ++r)
                rv += first_above_simd(buf.data(), n, 100);
        });
        assert(rs == rv);                             // identical positions
        assert(rs == static_cast<std::size_t>(reps) * hit_pos);
        std::cout << "  hit at " << label << ": scalar " << us_s
                  << " us, SIMD " << us_v << " us  (SIMD "
                  << (us_v ? static_cast<double>(us_s) / us_v : 0)
                  << "x over " << reps << " searches)\n";
        buf[hit_pos] = 10;                            // reset
    };

    race(3, 1'000'000, "index 3      (early)");
    race(n - 7, 200, "index n-7    (late) ");
    std::cout << "  same code, different verdicts: the in-first-block hit\n"
                 "  hovers near parity (16 bytes of vector machinery vs 4\n"
                 "  scalar compares -- fixed cost, noisy ratio), the late hit\n"
                 "  is a solid ~10x. Vectorizing a search is a bet on the hit\n"
                 "  distribution; measure it first.\n";
}

// ===========================================================================
// Demo 3: the gather. sum += table[idx[i]] with random indices. NEON has no
// gather instruction: the "SIMD" version must insert lanes one load at a
// time -- serial memory traffic in a vector register. Every index touches a
// fresh cache line (64 bytes moved, 4 used) and DRAM misses dominate both.
// ===========================================================================
float gather_sum_scalar(const float* table, const std::uint32_t* idx,
                        std::size_t n) {
    float s0 = 0, s1 = 0, s2 = 0, s3 = 0;             // day 01: 4 chains
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        s0 += table[idx[i + 0]];
        s1 += table[idx[i + 1]];
        s2 += table[idx[i + 2]];
        s3 += table[idx[i + 3]];
    }
    float s = (s0 + s1) + (s2 + s3);
    for (; i < n; ++i) s += table[idx[i]];
    return s;
}

#if defined(__aarch64__)
float gather_sum_simd(const float* table, const std::uint32_t* idx,
                      std::size_t n) {
    float32x4_t acc = vdupq_n_f32(0.0f);
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        // There is no vgatherq_f32. This IS the NEON "gather": four scalar
        // loads dressed up in lane inserts. The memory system sees exactly
        // the same four independent cache misses as the scalar loop.
        float32x4_t v = vdupq_n_f32(0.0f);
        v = vsetq_lane_f32(table[idx[i + 0]], v, 0);
        v = vsetq_lane_f32(table[idx[i + 1]], v, 1);
        v = vsetq_lane_f32(table[idx[i + 2]], v, 2);
        v = vsetq_lane_f32(table[idx[i + 3]], v, 3);
        acc = vaddq_f32(acc, v);
    }
    float s = vaddvq_f32(acc);
    for (; i < n; ++i) s += table[idx[i]];
    return s;
}
#elif defined(__AVX2__)
float gather_sum_simd(const float* table, const std::uint32_t* idx,
                      std::size_t n) {
    __m256 acc = _mm256_setzero_ps();
    std::size_t i = 0;
    for (; i + 8 <= n; i += 8) {
        const __m256i vi =
            _mm256_loadu_si256(reinterpret_cast<const __m256i*>(idx + i));
        // AVX2 has a real gather instruction -- but microarchitecturally it
        // still issues one load per lane; on random indices it seldom beats
        // scalar and can lose to it.
        acc = _mm256_add_ps(acc,
                            _mm256_i32gather_ps(table, vi, sizeof(float)));
    }
    __m128 lo = _mm256_castps256_ps128(acc);
    __m128 hi = _mm256_extractf128_ps(acc, 1);
    __m128 s4 = _mm_add_ps(lo, hi);
    __m128 sh = _mm_movehdup_ps(s4);
    __m128 s2 = _mm_add_ps(s4, sh);
    __m128 s1 = _mm_add_ss(s2, _mm_movehl_ps(sh, s2));
    float s = _mm_cvtss_f32(s1);
    for (; i < n; ++i) s += table[idx[i]];
    return s;
}
#else
float gather_sum_simd(const float* table, const std::uint32_t* idx,
                      std::size_t n) {
    return gather_sum_scalar(table, idx, n);
}
#endif

void demo_gather() {
    std::cout << "Demo 3: random gather -- table[idx[i]] defeats vector loads\n";
    constexpr std::size_t kTable = 1u << 24;          // 64 MiB: misses assured
    constexpr std::size_t n = 4'000'000;
    std::vector<float> table(kTable);
    for (std::size_t i = 0; i < kTable; ++i)
        table[i] = static_cast<float>(i & 1023) * 0.25f;
    std::vector<std::uint32_t> idx(n);
    std::uint64_t rng = 0xDEADBEEFCAFEull;
    for (std::size_t i = 0; i < n; ++i) {
        rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
        idx[i] = static_cast<std::uint32_t>(rng % kTable);
    }

    float rs = 0, rv = 0;
    const long long us_s =
        time_us([&] { rs = gather_sum_scalar(table.data(), idx.data(), n); });
    const long long us_v =
        time_us([&] { rv = gather_sum_simd(table.data(), idx.data(), n); });

    // Both accumulate multi-chain; lane orders differ across architectures
    // (NEON: 4 lanes like the scalar; AVX2: 8), so bound rather than demand
    // bit-equality:
    assert(std::abs(rs - rv) / std::abs(rs) < 1e-3f);
    std::cout << "  scalar: " << us_s << " us, \"SIMD\": " << us_v << " us -> "
              << (us_v ? static_cast<double>(us_s) / us_v : 0)
              << "x (~1x: both are bound by independent cache misses)\n"
              << "  each lookup drags a 64-byte line for 4 useful bytes; the\n"
              << "  fix is layout (sort/bucket by index, SoA, pre-permute),\n"
              << "  not intrinsics\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 03: When SIMD Does NOT Help\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_memory_bound();
    std::cout << '\n';
    curriculum::demo_early_exit();
    std::cout << '\n';
    curriculum::demo_gather();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Compute arithmetic intensity FIRST: ops per byte moved. Below\n"
        "     the roofline ridge the kernel is memory-bound and SIMD buys ~0\n"
        "     (demo 1: streaming add, ~1x on a DRAM-sized working set).\n"
        "  2. SIMD cannot branch per lane -- it blends both sides. That beats\n"
        "     mispredicting branches, but early exits erase the win (demo 2:\n"
        "     near-parity on first-block hits vs ~10x on late hits --\n"
        "     vectorizing a search is a bet on the hit distribution).\n"
        "  3. Random gathers defeat vector loads: NEON has none (lane inserts\n"
        "     = serial loads), AVX2's is one line per lane anyway. Fix the\n"
        "     LAYOUT, not the instructions (demo 3: ~1x).\n"
        "  4. The honest workflow: estimate intensity -> check the hit/branch\n"
        "     distribution -> vectorize only what's compute-bound and\n"
        "     straight-line -- then verify with day 01's remarks flags.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - "Roofline model" (Wikipedia) — arithmetic intensity, the ridge point,
//   and why a memory-bound kernel gets ~0 from SIMD —
//   https://en.wikipedia.org/wiki/Roofline_model
// - Agner Fog, "The microarchitecture of Intel/AMD/VIA CPUs" — gather cost,
//   port throughput, and the blend-vs-branch tradeoff by core —
//   https://www.agner.org/optimize/microarchitecture.pdf
// - cppreference: std::experimental::simd — portable vector types to express
//   the compute-bound kernels and skip the rest —
//   https://en.cppreference.com/w/cpp/experimental/simd
// - Daniel Lemire, "Microbenchmarking calls for idealized conditions" — how
//   to measure a SIMD win honestly before you claim one —
//   https://lemire.me/blog/2018/01/16/microbenchmarking-calls-for-idealized-conditions/
// =============================================================================
