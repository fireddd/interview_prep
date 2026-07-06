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
Exercise -- Day 02: NEON kernels (dot product + byte search)
============================================================

Fill in the SIMD paths of dot_simd() and find_byte_simd() so the asserts
pass. Study content/day_02_neon_intrinsics.cpp first. Scalar references are
given; on a non-SIMD build the fallbacks already pass -- the exercise is the
#if defined(__aarch64__) blocks (this machine) and, if you want the x86 rep,
the #elif defined(__AVX2__) blocks (check them with
  clang++ --target=x86_64-apple-macos12 -mavx2 -mfma -c exercise_day_02.cpp).

dot_simd recipe (NEON):
  acc = vdupq_n_f32(0);            // 4 lanes of partial sums
  per 4 floats: acc = vfmaq_f32(acc, vld1q_f32(a+i), vld1q_f32(b+i));
  s = vaddvq_f32(acc);             // horizontal reduce ONCE, after the loop
  scalar tail for n % 4.

find_byte_simd recipe (NEON) -- the movemask replacement:
  per 16 bytes: eq = vceqq_u8(vld1q_u8(p+i), vdupq_n_u8(needle));
  nib = vshrn_n_u16(vreinterpretq_u16_u8(eq), 4);   // 4 bits per byte
  mask = vget_lane_u64(vreinterpret_u64_u8(nib), 0);
  if (mask) return i + (__builtin_ctzll(mask) >> 2);
  scalar tail for n % 16.

Quiz:
Q1: Why accumulate in lanes and reduce once at the end, instead of
    vaddvq inside the loop?
A1: horizontal reductions serialize the lanes (log-depth shuffle+add) and
    break the loop's independent dependence chains; done per-iteration they
    cost more than the multiply-adds they follow.
Q2: Why >> 2 after __builtin_ctzll?
A2: the shrn trick yields FOUR mask bits per original byte, so the bit index
    of the first set bit is 4x the byte index.
Q3: Is dot_simd == dot_scalar bit-for-bit?
A3: no -- 4 partial sums reassociate the additions; compare against a wide
    (double) reference with a tolerance instead.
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
    // TODO(you): NEON per the recipe above.
    (void)a; (void)b; (void)n;
    return -1.0f;
}

std::size_t find_byte_simd(const std::uint8_t* p, std::size_t n,
                           std::uint8_t needle) {
    // TODO(you): NEON per the recipe above (vceqq_u8 + shrn nibble mask).
    (void)p; (void)n; (void)needle;
    return n + 1;   // wrong on purpose
}
#elif defined(__AVX2__)
float dot_simd(const float* a, const float* b, std::size_t n) {
    // TODO(you, x86): _mm256_fmadd_ps loop + 256->128->64->32 reduce.
    (void)a; (void)b; (void)n;
    return -1.0f;
}

std::size_t find_byte_simd(const std::uint8_t* p, std::size_t n,
                           std::uint8_t needle) {
    // TODO(you, x86): _mm256_cmpeq_epi8 + _mm256_movemask_epi8 + ctz.
    (void)p; (void)n; (void)needle;
    return n + 1;
}
#else
float dot_simd(const float* a, const float* b, std::size_t n) {
    return dot_scalar(a, b, n);                 // portable fallback passes
}
std::size_t find_byte_simd(const std::uint8_t* p, std::size_t n,
                           std::uint8_t needle) {
    return find_byte_scalar(p, n, needle);
}
#endif

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) dot product: bounded against the double reference.
    {
        constexpr std::size_t n = 100'003;      // deliberately n % 4 != 0
        std::vector<float> a(n), b(n);
        for (std::size_t i = 0; i < n; ++i) {
            a[i] = 0.5f + static_cast<float>(i % 101) * 0.01f;
            b[i] = 1.0f - static_cast<float>(i % 53) * 0.005f;
        }
        const double ref = dot_reference(a.data(), b.data(), n);
        const float rv = dot_simd(a.data(), b.data(), n);
        assert(std::fabs(rv - ref) / std::fabs(ref) < 1e-3);
    }

    // 2) byte find: exact, including tail cases and not-found.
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
        // Two needles: must return the FIRST.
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
