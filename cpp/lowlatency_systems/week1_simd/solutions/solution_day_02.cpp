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
Reference solution -- Day 02: NEON dot product and byte search (with AVX2
equivalents). Lane-parallel loop, one horizontal reduce, scalar tail; the
byte search uses vceqq_u8 + the vshrn nibble-mask (arm64's movemask idiom)
or _mm256_movemask_epi8 on x86.
*/

namespace curriculum {

float dot_scalar(const float* a, const float* b, std::size_t n) {
    float s = 0.0f;
    for (std::size_t i = 0; i < n; ++i) s += a[i] * b[i];
    return s;
}

double dot_reference(const float* a, const float* b, std::size_t n) {
    double s = 0.0;
    for (std::size_t i = 0; i < n; ++i)
        s += static_cast<double>(a[i]) * static_cast<double>(b[i]);
    return s;
}

std::size_t find_byte_scalar(const std::uint8_t* p, std::size_t n,
                             std::uint8_t needle) {
    for (std::size_t i = 0; i < n; ++i)
        if (p[i] == needle) return i;
    return n;
}

#if defined(__aarch64__)
float dot_simd(const float* a, const float* b, std::size_t n) {
    float32x4_t acc = vdupq_n_f32(0.0f);
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4)
        acc = vfmaq_f32(acc, vld1q_f32(a + i), vld1q_f32(b + i));
    float s = vaddvq_f32(acc);
    for (; i < n; ++i) s += a[i] * b[i];
    return s;
}

std::size_t find_byte_simd(const std::uint8_t* p, std::size_t n,
                           std::uint8_t needle) {
    const uint8x16_t vneedle = vdupq_n_u8(needle);
    std::size_t i = 0;
    for (; i + 16 <= n; i += 16) {
        const uint8x16_t eq = vceqq_u8(vld1q_u8(p + i), vneedle);
        const std::uint64_t mask = vget_lane_u64(
            vreinterpret_u64_u8(vshrn_n_u16(vreinterpretq_u16_u8(eq), 4)), 0);
        if (mask != 0)
            return i + (static_cast<std::size_t>(__builtin_ctzll(mask)) >> 2);
    }
    for (; i < n; ++i)
        if (p[i] == needle) return i;
    return n;
}
#elif defined(__AVX2__)
float dot_simd(const float* a, const float* b, std::size_t n) {
    __m256 acc = _mm256_setzero_ps();
    std::size_t i = 0;
    for (; i + 8 <= n; i += 8)
        acc = _mm256_fmadd_ps(_mm256_loadu_ps(a + i), _mm256_loadu_ps(b + i),
                              acc);
    __m128 lo = _mm256_castps256_ps128(acc);
    __m128 hi = _mm256_extractf128_ps(acc, 1);
    __m128 sum4 = _mm_add_ps(lo, hi);
    __m128 shuf = _mm_movehdup_ps(sum4);
    __m128 sum2 = _mm_add_ps(sum4, shuf);
    __m128 sum1 = _mm_add_ss(sum2, _mm_movehl_ps(shuf, sum2));
    float s = _mm_cvtss_f32(sum1);
    for (; i < n; ++i) s += a[i] * b[i];
    return s;
}

std::size_t find_byte_simd(const std::uint8_t* p, std::size_t n,
                           std::uint8_t needle) {
    const __m256i vneedle = _mm256_set1_epi8(static_cast<char>(needle));
    std::size_t i = 0;
    for (; i + 32 <= n; i += 32) {
        const __m256i chunk =
            _mm256_loadu_si256(reinterpret_cast<const __m256i*>(p + i));
        const std::uint32_t mask = static_cast<std::uint32_t>(
            _mm256_movemask_epi8(_mm256_cmpeq_epi8(chunk, vneedle)));
        if (mask != 0) return i + static_cast<std::size_t>(__builtin_ctz(mask));
    }
    for (; i < n; ++i)
        if (p[i] == needle) return i;
    return n;
}
#else
float dot_simd(const float* a, const float* b, std::size_t n) {
    return dot_scalar(a, b, n);
}
std::size_t find_byte_simd(const std::uint8_t* p, std::size_t n,
                           std::uint8_t needle) {
    return find_byte_scalar(p, n, needle);
}
#endif

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    {
        constexpr std::size_t n = 100'003;
        std::vector<float> a(n), b(n);
        for (std::size_t i = 0; i < n; ++i) {
            a[i] = 0.5f + static_cast<float>(i % 101) * 0.01f;
            b[i] = 1.0f - static_cast<float>(i % 53) * 0.005f;
        }
        const double ref = dot_reference(a.data(), b.data(), n);
        const float rv = dot_simd(a.data(), b.data(), n);
        assert(std::fabs(rv - ref) / std::fabs(ref) < 1e-3);
    }

    {
        std::vector<std::uint8_t> buf(1000, 'x');
        assert(find_byte_simd(buf.data(), buf.size(), '|') == buf.size());
        for (std::size_t pos : {std::size_t{0}, std::size_t{3},
                                std::size_t{15}, std::size_t{16},
                                std::size_t{17}, std::size_t{995}}) {
            buf[pos] = '|';
            assert(find_byte_simd(buf.data(), buf.size(), '|') == pos);
            assert(find_byte_simd(buf.data(), buf.size(), '|') ==
                   find_byte_scalar(buf.data(), buf.size(), '|'));
            buf[pos] = 'x';
        }
        buf[40] = '|';
        buf[41] = '|';
        assert(find_byte_simd(buf.data(), buf.size(), '|') == 40);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
