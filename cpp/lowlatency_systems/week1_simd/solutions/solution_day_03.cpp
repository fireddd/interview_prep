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
Reference solution -- Day 03: roofline arithmetic + branchless SIMD blend.
tiered_fee computes both fee paths per lane and selects with vbslq_f32
(NEON) / _mm256_blendv_ps (AVX2) -- the standard way to vectorize an if/else.
*/

namespace curriculum {

double arithmetic_intensity(double flops, double bytes_loaded,
                            double bytes_stored) {
    const double bytes = bytes_loaded + bytes_stored;
    return bytes > 0.0 ? flops / bytes : 0.0;
}

bool is_memory_bound(double intensity, double peak_flops,
                     double peak_bw_bytes) {
    return intensity < peak_flops / peak_bw_bytes;   // below the ridge point
}

void tiered_fee(const std::vector<float>& prices, std::vector<float>& out,
                float thr, float in_fee, float out_fee) {
    const std::size_t n = prices.size();
    std::size_t i = 0;
#if defined(__aarch64__)
    const float32x4_t vthr = vdupq_n_f32(thr);
    const float32x4_t vin = vdupq_n_f32(in_fee);
    const float32x4_t vout = vdupq_n_f32(out_fee);
    for (; i + 4 <= n; i += 4) {
        const float32x4_t px = vld1q_f32(prices.data() + i);
        const uint32x4_t cmp = vcgtq_f32(px, vthr);      // per-lane mask
        const float32x4_t fee = vbslq_f32(cmp, vin, vout);  // blend
        vst1q_f32(out.data() + i, vmulq_f32(px, fee));
    }
#elif defined(__AVX2__)
    const __m256 vthr = _mm256_set1_ps(thr);
    const __m256 vin = _mm256_set1_ps(in_fee);
    const __m256 vout = _mm256_set1_ps(out_fee);
    for (; i + 8 <= n; i += 8) {
        const __m256 px = _mm256_loadu_ps(prices.data() + i);
        const __m256 cmp = _mm256_cmp_ps(px, vthr, _CMP_GT_OQ);
        const __m256 fee = _mm256_blendv_ps(vout, vin, cmp);
        _mm256_storeu_ps(out.data() + i, _mm256_mul_ps(px, fee));
    }
#endif
    for (; i < n; ++i)                                   // scalar tail
        out[i] = prices[i] * (prices[i] > thr ? in_fee : out_fee);
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    assert(std::fabs(arithmetic_intensity(2, 8, 4) - 2.0 / 12.0) < 1e-12);
    assert(arithmetic_intensity(100, 0, 0) == 0.0);

    assert(is_memory_bound(0.167, 100e9, 50e9) == true);
    assert(is_memory_bound(8.0, 100e9, 50e9) == false);

    {
        constexpr std::size_t n = 100'001;
        std::vector<float> px(n), out(n);
        std::uint64_t rng = 0xABCDEF987654ull;
        for (std::size_t i = 0; i < n; ++i) {
            rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
            px[i] = 50.0f + static_cast<float>(rng % 1000) * 0.1f;
        }
        tiered_fee(px, out, 100.0f, 1.25f, 0.75f);
        for (std::size_t i = 0; i < n; ++i) {
            const float expect = px[i] * (px[i] > 100.0f ? 1.25f : 0.75f);
            assert(out[i] == expect);
        }
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
