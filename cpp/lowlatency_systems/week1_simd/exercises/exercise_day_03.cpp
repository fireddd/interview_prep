#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <vector>

#if defined(__aarch64__)
#include <arm_neon.h>
#elif defined(__AVX2__)
#include <immintrin.h>
#endif

/*
Exercise -- Day 03: arithmetic intensity + branchless SIMD blend
================================================================

Fill in the three functions so the asserts pass. Study
content/day_03_when_simd_fails.cpp first.

arithmetic_intensity(flops, bytes_loaded, bytes_stored):
  ops per byte MOVED: flops / (loaded + stored). Return 0 if no bytes move.

is_memory_bound(intensity, peak_flops, peak_bw_bytes):
  A kernel is memory-bound when its intensity is below the machine's ridge
  point, intensity < peak_flops / peak_bw. (This is the whole roofline model
  in one comparison -- know it cold.)

tiered_fee(prices, out, thr, in_fee, out_fee):
  out[i] = prices[i] * (prices[i] > thr ? in_fee : out_fee)
  Write it BRANCHLESS in SIMD (this machine: NEON):
    cmp  = vcgtq_f32(px, vthr)                 // lane mask, 0xFFFFFFFF/0
    fee  = vbslq_f32(cmp, vin, vout)           // blend: both sides computed
    out  = vmulq_f32(px, fee)
  plus a scalar tail. (AVX2: _mm256_cmp_ps + _mm256_blendv_ps.) A scalar
  fallback for other targets is fine and provided in the recipe's shape.

Quiz:
Q1: The blend computes BOTH fee paths for every lane. When is that a win?
A1: when the scalar branch would mispredict often (unpredictable data): a
    ~15-20 cycle flush per miss dwarfs one extra multiply per lane. On
    perfectly predictable data the scalar branch is near-free and blending
    can be a wash.
Q2: Your kernel does 1 FMA (2 flops) per 8 bytes loaded + 4 stored. On a
    machine with 100 GFLOP/s and 50 GB/s, is it memory-bound?
A2: intensity = 2/12 = 0.167; ridge = 100/50 = 2 flops/byte. 0.167 << 2 ->
    memory-bound; SIMD won't help until you raise intensity (fuse passes,
    shrink types, block for cache).
Q3: Why does sorting the indices help a gather-heavy loop?
A3: sorted indices turn random line touches into sequential/streaming access
    -- the prefetcher works again and each 64-byte line serves several
    consecutive lookups instead of 4 bytes.
*/

namespace curriculum {

double arithmetic_intensity(double flops, double bytes_loaded,
                            double bytes_stored) {
    // TODO(you)
    (void)flops; (void)bytes_loaded; (void)bytes_stored;
    return -1.0;
}

bool is_memory_bound(double intensity, double peak_flops,
                     double peak_bw_bytes) {
    // TODO(you)
    (void)intensity; (void)peak_flops; (void)peak_bw_bytes;
    return false;
}

void tiered_fee(const std::vector<float>& prices, std::vector<float>& out,
                float thr, float in_fee, float out_fee) {
    // TODO(you): branchless SIMD blend per the recipe (+ scalar tail).
    (void)prices; (void)out; (void)thr; (void)in_fee; (void)out_fee;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) intensity arithmetic.
    assert(std::fabs(arithmetic_intensity(2, 8, 4) - 2.0 / 12.0) < 1e-12);
    assert(arithmetic_intensity(100, 0, 0) == 0.0);

    // 2) roofline verdicts (peak 100 GFLOP/s, 50 GB/s -> ridge = 2.0).
    assert(is_memory_bound(0.167, 100e9, 50e9) == true);
    assert(is_memory_bound(8.0, 100e9, 50e9) == false);

    // 3) the blend: exact vs the branchy scalar reference.
    {
        constexpr std::size_t n = 100'001;      // force a scalar tail
        std::vector<float> px(n), out(n);
        std::uint64_t rng = 0xABCDEF987654ull;
        for (std::size_t i = 0; i < n; ++i) {
            rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
            px[i] = 50.0f + static_cast<float>(rng % 1000) * 0.1f;  // 50..150
        }
        tiered_fee(px, out, 100.0f, 1.25f, 0.75f);
        for (std::size_t i = 0; i < n; ++i) {
            const float expect = px[i] * (px[i] > 100.0f ? 1.25f : 0.75f);
            assert(out[i] == expect);            // exact: same mul either way
        }
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
