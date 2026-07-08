#include <cassert>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

#if defined(__aarch64__)
#include <arm_neon.h>
#elif defined(__AVX2__)
#include <immintrin.h>
#endif

/*
Day 02: SIMD Intrinsics Hands-On -- NEON (with the AVX2 Equivalents)
====================================================================

When the auto-vectorizer can't or won't (day 01), you write the vector code
yourself with INTRINSICS: functions that map ~1:1 to SIMD instructions but let
the compiler do register allocation and scheduling. This file implements three
kernels that actually appear in trading systems, three ways each -- scalar,
ARM NEON (this machine: 128-bit registers, so 4 floats or 16 bytes per op),
and x86 AVX2 (256-bit: 8 floats / 32 bytes) inside #ifdef __AVX2__ so the same
file is the lesson on both architectures. Correctness is asserted against the
scalar reference; speedups are measured and printed.

The kernels and their NEON vocabulary:
  1. DOT PRODUCT (signal = weights . features): vld1q_f32 loads 4 floats,
     vfmaq_f32 does fused multiply-add per lane (acc = acc + a*b), and
     vaddvq_f32 reduces the 4 lanes to one scalar at the END. Note the
     structure: lanes stay independent inside the loop (4 partial sums), one
     horizontal reduce at the end -- horizontal ops are slow, so you hoist
     them out of loops. This is day 01's multi-accumulator trick with the
     chains made explicit as register lanes, and the same rounding-order
     caveat applies (we assert against a double-precision reference with a
     tolerance).
  2. MIN/MAX SCAN over a price array (bands, limits, circuit breakers):
     vminq_f32/vmaxq_f32 keep 4 running mins/maxes; vminvq_f32/vmaxvq_f32
     reduce at the end. Min/max are EXACT (no rounding), so the assert is
     equality.
  3. BYTE SCANNING (find the next '|' delimiter in a FIX message):
     vceqq_u8 compares 16 bytes at once giving 0xFF/0x00 per byte. x86 has
     PMOVMSKB (_mm256_movemask_epi8) to compress those to a bitmask; NEON has
     no movemask, and the idiomatic arm64 replacement is the SHRN trick:
     reinterpret the 16 compare bytes as 8 u16, vshrn_n_u16(x, 4) narrows
     each u16 to a byte keeping 4 bits per original byte, and the resulting
     64-bit scalar is a nibble-mask -- __builtin_ctzll(mask) >> 2 is the index
     of the first match. Parsing engines (FIX, ITCH, JSON -- simdjson works
     this way) are built on exactly this pattern.

Why HFT asks this: feed handlers parse millions of messages/s (kernel 3),
strategies are dot products over books and signals (kernel 1), and risk checks
are scans (kernel 2). Knowing that 16 bytes per instruction beats a byte-wise
loop -- and being able to write it -- is table stakes for the "make this
parser faster" interview.

What you will be able to do after this lesson:
    - Write NEON loads/FMA/compares/reductions and their AVX2 twins.
    - Explain lane-parallel vs horizontal operations and why reductions
      belong outside loops.
    - Reproduce movemask on arm64 with the shrn nibble-mask trick.
    - Say which asserts may be exact (min/max, byte finds) and which need
      tolerance (FP reassociation) -- and why.

Interview checkpoints:
    - "Write a SIMD dot product." (partial sums per lane, one horizontal add
      at the end, scalar tail for n % width)
    - "How do you find a byte in a buffer 16-at-a-time on ARM, where there's
      no PMOVMSKB?" (vceqq_u8 + shrn nibble mask + ctz)
    - "Your SIMD dot product gives a slightly different answer than the
      scalar one. Bug?" (no -- reassociation; bound it, or use integer ticks
      when exactness is contractual)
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
// Kernel 1: dot product
// ===========================================================================
float dot_scalar(const float* a, const float* b, std::size_t n) {
    float s = 0.0f;
    for (std::size_t i = 0; i < n; ++i) s += a[i] * b[i];
    return s;
}

// Exact reference in double for the tolerance asserts.
double dot_reference(const float* a, const float* b, std::size_t n) {
    double s = 0.0;
    for (std::size_t i = 0; i < n; ++i)
        s += static_cast<double>(a[i]) * static_cast<double>(b[i]);
    return s;
}

#if defined(__aarch64__)
float dot_simd(const float* a, const float* b, std::size_t n) {
    // 4 independent partial sums live in the 4 lanes of acc.
    float32x4_t acc = vdupq_n_f32(0.0f);
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        const float32x4_t va = vld1q_f32(a + i);      // load 4 floats
        const float32x4_t vb = vld1q_f32(b + i);
        acc = vfmaq_f32(acc, va, vb);                 // acc += va * vb (fused)
    }
    float s = vaddvq_f32(acc);                        // ONE horizontal reduce
    for (; i < n; ++i) s += a[i] * b[i];              // scalar tail
    return s;
}
#elif defined(__AVX2__)
float dot_simd(const float* a, const float* b, std::size_t n) {
    // 8 partial sums in a ymm register; same shape as the NEON version.
    __m256 acc = _mm256_setzero_ps();
    std::size_t i = 0;
    for (; i + 8 <= n; i += 8) {
        const __m256 va = _mm256_loadu_ps(a + i);     // unaligned load, 8 floats
        const __m256 vb = _mm256_loadu_ps(b + i);
        acc = _mm256_fmadd_ps(va, vb, acc);           // acc = va*vb + acc (FMA3)
    }
    // Horizontal reduce: 256 -> 128 -> 64 -> 32 bits.
    __m128 lo = _mm256_castps256_ps128(acc);
    __m128 hi = _mm256_extractf128_ps(acc, 1);
    __m128 sum4 = _mm_add_ps(lo, hi);                 // 4 partial sums
    __m128 shuf = _mm_movehdup_ps(sum4);              // [1,1,3,3]
    __m128 sum2 = _mm_add_ps(sum4, shuf);             // [0+1, ., 2+3, .]
    __m128 sum1 = _mm_add_ss(sum2, _mm_movehl_ps(shuf, sum2));
    float s = _mm_cvtss_f32(sum1);
    for (; i < n; ++i) s += a[i] * b[i];
    return s;
}
#else
float dot_simd(const float* a, const float* b, std::size_t n) {
    return dot_scalar(a, b, n);                       // portable fallback
}
#endif

void demo_dot_product() {
    std::cout << "Demo 1: dot product -- scalar vs SIMD lanes\n";
    constexpr std::size_t n = 4'000'000;
    std::vector<float> a(n), b(n);
    for (std::size_t i = 0; i < n; ++i) {
        a[i] = 0.5f + static_cast<float>(i % 101) * 0.01f;
        b[i] = 1.0f - static_cast<float>(i % 53) * 0.005f;
    }

    float rs = 0, rv = 0;
    const long long us_s = time_us([&] { rs = dot_scalar(a.data(), b.data(), n); });
    const long long us_v = time_us([&] { rv = dot_simd(a.data(), b.data(), n); });

    const double ref = dot_reference(a.data(), b.data(), n);
    assert(std::fabs(rs - ref) / std::fabs(ref) < 5e-3);
    assert(std::fabs(rv - ref) / std::fabs(ref) < 5e-3);   // tolerance: reassoc

    std::cout << "  scalar: " << us_s << " us, SIMD: " << us_v << " us  ("
              << (us_v ? static_cast<double>(us_s) / us_v : 0)
              << "x on this machine)\n"
              << "  both within 5e-3 of the double-precision reference "
                 "(asserted)\n";
}

// ===========================================================================
// Kernel 2: min/max scan over a price array (exact -- no rounding involved)
// ===========================================================================
struct MinMax {
    float lo, hi;
};

MinMax minmax_scalar(const float* p, std::size_t n) {
    float lo = p[0], hi = p[0];
    for (std::size_t i = 1; i < n; ++i) {
        if (p[i] < lo) lo = p[i];
        if (p[i] > hi) hi = p[i];
    }
    return {lo, hi};
}

#if defined(__aarch64__)
MinMax minmax_simd(const float* p, std::size_t n) {
    float32x4_t vlo = vdupq_n_f32(p[0]);
    float32x4_t vhi = vlo;
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        const float32x4_t v = vld1q_f32(p + i);
        vlo = vminq_f32(vlo, v);                      // 4 running minima
        vhi = vmaxq_f32(vhi, v);                      // 4 running maxima
    }
    float lo = vminvq_f32(vlo);                       // horizontal, once
    float hi = vmaxvq_f32(vhi);
    for (; i < n; ++i) {
        if (p[i] < lo) lo = p[i];
        if (p[i] > hi) hi = p[i];
    }
    return {lo, hi};
}
#elif defined(__AVX2__)
MinMax minmax_simd(const float* p, std::size_t n) {
    __m256 vlo = _mm256_set1_ps(p[0]);
    __m256 vhi = vlo;
    std::size_t i = 0;
    for (; i + 8 <= n; i += 8) {
        const __m256 v = _mm256_loadu_ps(p + i);
        vlo = _mm256_min_ps(vlo, v);
        vhi = _mm256_max_ps(vhi, v);
    }
    // Reduce 8 lanes -> 1: fold 256 to 128, then shuffle-and-min twice.
    __m128 lo4 = _mm_min_ps(_mm256_castps256_ps128(vlo),
                            _mm256_extractf128_ps(vlo, 1));
    lo4 = _mm_min_ps(lo4, _mm_shuffle_ps(lo4, lo4, _MM_SHUFFLE(2, 3, 0, 1)));
    lo4 = _mm_min_ps(lo4, _mm_shuffle_ps(lo4, lo4, _MM_SHUFFLE(1, 0, 3, 2)));
    __m128 hi4 = _mm_max_ps(_mm256_castps256_ps128(vhi),
                            _mm256_extractf128_ps(vhi, 1));
    hi4 = _mm_max_ps(hi4, _mm_shuffle_ps(hi4, hi4, _MM_SHUFFLE(2, 3, 0, 1)));
    hi4 = _mm_max_ps(hi4, _mm_shuffle_ps(hi4, hi4, _MM_SHUFFLE(1, 0, 3, 2)));
    float lo = _mm_cvtss_f32(lo4);
    float hi = _mm_cvtss_f32(hi4);
    for (; i < n; ++i) {
        if (p[i] < lo) lo = p[i];
        if (p[i] > hi) hi = p[i];
    }
    return {lo, hi};
}
#else
MinMax minmax_simd(const float* p, std::size_t n) { return minmax_scalar(p, n); }
#endif

void demo_minmax_scan() {
    std::cout << "Demo 2: min/max price scan -- exact SIMD\n";
    constexpr std::size_t n = 4'000'000;
    std::vector<float> px(n);
    std::uint64_t rng = 0xC0FFEE123456789ull;
    for (std::size_t i = 0; i < n; ++i) {
        rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
        px[i] = 100.0f + static_cast<float>(rng % 10'000) * 0.01f;
    }
    // Plant known extremes at awkward (non-multiple-of-width) positions:
    px[n - 3] = 5.0f;
    px[7] = 999.75f;

    MinMax ms{}, mv{};
    const long long us_s = time_us([&] { ms = minmax_scalar(px.data(), n); });
    const long long us_v = time_us([&] { mv = minmax_simd(px.data(), n); });

    assert(ms.lo == 5.0f && ms.hi == 999.75f);
    assert(mv.lo == ms.lo && mv.hi == ms.hi);         // EXACT equality
    std::cout << "  scalar: " << us_s << " us, SIMD: " << us_v << " us  ("
              << (us_v ? static_cast<double>(us_s) / us_v : 0)
              << "x); results bit-identical (asserted)\n";
}

// ===========================================================================
// Kernel 3: find the next delimiter byte, 16 at a time (FIX parsing)
// ===========================================================================
std::size_t find_byte_scalar(const std::uint8_t* buf, std::size_t n,
                             std::uint8_t needle) {
    for (std::size_t i = 0; i < n; ++i)
        if (buf[i] == needle) return i;
    return n;                                          // not found
}

#if defined(__aarch64__)
std::size_t find_byte_simd(const std::uint8_t* buf, std::size_t n,
                           std::uint8_t needle) {
    const uint8x16_t vneedle = vdupq_n_u8(needle);
    std::size_t i = 0;
    for (; i + 16 <= n; i += 16) {
        const uint8x16_t chunk = vld1q_u8(buf + i);
        const uint8x16_t eq = vceqq_u8(chunk, vneedle);   // 0xFF per match
        // The arm64 movemask replacement: narrow each 16-bit pair with a
        // 4-bit shift, yielding a 64-bit value carrying 4 bits PER BYTE.
        const uint8x8_t nib =
            vshrn_n_u16(vreinterpretq_u16_u8(eq), 4);
        const std::uint64_t mask =
            vget_lane_u64(vreinterpret_u64_u8(nib), 0);
        if (mask != 0)
            return i + (static_cast<std::size_t>(__builtin_ctzll(mask)) >> 2);
    }
    for (; i < n; ++i)
        if (buf[i] == needle) return i;
    return n;
}
#elif defined(__AVX2__)
std::size_t find_byte_simd(const std::uint8_t* buf, std::size_t n,
                           std::uint8_t needle) {
    const __m256i vneedle = _mm256_set1_epi8(static_cast<char>(needle));
    std::size_t i = 0;
    for (; i + 32 <= n; i += 32) {
        const __m256i chunk =
            _mm256_loadu_si256(reinterpret_cast<const __m256i*>(buf + i));
        const __m256i eq = _mm256_cmpeq_epi8(chunk, vneedle);
        // x86 has the real movemask: 1 bit per byte, 32 bits total.
        const std::uint32_t mask =
            static_cast<std::uint32_t>(_mm256_movemask_epi8(eq));
        if (mask != 0)
            return i + static_cast<std::size_t>(__builtin_ctz(mask));
    }
    for (; i < n; ++i)
        if (buf[i] == needle) return i;
    return n;
}
#else
std::size_t find_byte_simd(const std::uint8_t* buf, std::size_t n,
                           std::uint8_t needle) {
    return find_byte_scalar(buf, n, needle);
}
#endif

void demo_find_delimiter() {
    std::cout << "Demo 3: FIX-style delimiter scan, 16 bytes per instruction\n";
    // A synthetic FIX-ish message stream: fields separated by '|' (stand-in
    // for SOH, 0x01). We repeatedly find the next delimiter -- the inner loop
    // of every feed parser.
    constexpr std::size_t n = 1u << 22;               // 4 MiB of message bytes
    std::vector<std::uint8_t> buf(n);
    std::uint64_t rng = 0xFEEDFACE12345ull;
    for (std::size_t i = 0; i < n; ++i) {
        rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17;
        buf[i] = static_cast<std::uint8_t>('0' + (rng % 75));  // printable, no '|'
    }
    // Sprinkle delimiters at pseudo-random gaps (mean field ~ 24 bytes):
    std::size_t expected_count = 0;
    for (std::size_t i = 13; i < n; i += 7 + (i * 2654435761u % 35)) {
        buf[i] = '|';
        ++expected_count;
    }

    auto tokenize = [&](auto&& finder) {
        std::size_t fields = 0, pos = 0, checksum = 0;
        while (pos < n) {
            const std::size_t next = finder(buf.data() + pos, n - pos,
                                            static_cast<std::uint8_t>('|'));
            if (pos + next >= n) break;
            pos += next + 1;                          // skip the delimiter
            ++fields;
            checksum ^= pos;                          // field-boundary digest
        }
        return std::pair<std::size_t, std::size_t>{fields, checksum};
    };

    std::pair<std::size_t, std::size_t> rs, rv;
    const long long us_s = time_us([&] { rs = tokenize(find_byte_scalar); });
    const long long us_v = time_us([&] { rv = tokenize(find_byte_simd); });

    assert(rs.first == expected_count);               // scalar found them all
    assert(rv == rs);                                 // SIMD: identical fields
    std::cout << "  " << rs.first << " fields tokenized; boundaries identical "
                 "(asserted)\n"
              << "  scalar: " << us_s << " us, SIMD: " << us_v << " us  ("
              << (us_v ? static_cast<double>(us_s) / us_v : 0)
              << "x)\n"
              << "  NEON has no PMOVMSKB; the vshrn nibble-mask + ctz>>2 is\n"
              << "  the arm64 idiom (simdjson, memchr implementations)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 02: SIMD Intrinsics Hands-On -- NEON (+AVX2 equivalents)\n";
    std::cout << std::string(72, '=') << "\n";
#if defined(__aarch64__)
    std::cout << "[active SIMD path: ARM NEON, 128-bit]\n\n";
#elif defined(__AVX2__)
    std::cout << "[active SIMD path: x86 AVX2, 256-bit]\n\n";
#else
    std::cout << "[active SIMD path: none -- scalar fallbacks]\n\n";
#endif
    curriculum::demo_dot_product();
    std::cout << '\n';
    curriculum::demo_minmax_scan();
    std::cout << '\n';
    curriculum::demo_find_delimiter();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Intrinsics = you choose the instructions, the compiler handles\n"
        "     registers/scheduling. NEON is 128-bit (4 floats, 16 bytes);\n"
        "     AVX2 is 256-bit. Same kernel shape on both: lane-parallel loop,\n"
        "     horizontal reduce ONCE at the end, scalar tail for n % width.\n"
        "  2. Assert what can be exact (min/max, byte positions) exactly, and\n"
        "     bound what can't (FP reassociation in the dot product).\n"
        "  3. Byte scanning: vceqq_u8 compares 16 bytes/op; arm64 replaces\n"
        "     movemask with the vshrn nibble-mask trick (4 bits/byte, ctz>>2).\n"
        "     This pattern is the core of every fast parser.\n"
        "  4. The AVX2 paths in this file are complete and compile under\n"
        "     -mavx2 on x86 -- porting SIMD code means porting the MOVEMASK\n"
        "     idiom and the reduce, not the loop structure.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Intel Intrinsics Guide — searchable reference for every AVX2 intrinsic
//   in this file, with latency/throughput and the movemask idiom —
//   https://www.intel.com/content/www/us/en/docs/intrinsics-guide/index.html
// - Arm NEON Intrinsics Reference — vceqq_u8, vshrn, vminvq and the rest of
//   the arm64 lane-parallel toolkit used here —
//   https://developer.arm.com/architectures/instruction-sets/intrinsics/
// - Daniel Lemire, "Pruning spaces faster on ARM ... vector table lookups"
//   — the arm64 vshrn nibble-mask trick that replaces x86 MOVEMASK —
//   https://lemire.me/blog/2017/07/10/pruning-spaces-faster-on-arm-processors-with-vector-table-lookups/
// =============================================================================
