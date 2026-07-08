#include <cassert>
#include <chrono>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <string>
#include <vector>

/*
Day 01: Auto-Vectorization -- and How to Prove It Happened
==========================================================

A modern core is a SIMD machine that also happens to run scalar code. NEON
(every arm64 chip, including this Mac) has 128-bit vector registers: one
instruction adds 4 floats or 2 doubles at once. AVX2 (x86) is 256-bit -- 8
floats; AVX-512 doubles that again. The FIRST way to use them is not
intrinsics: it is writing loops the compiler can AUTO-VECTORIZE at -O2/-O3.
The compiler proves the loop's iterations are independent, then rewrites it to
process a whole register per iteration plus a scalar tail. Your job is to (a)
not write the things that make that proof impossible, and (b) VERIFY what the
compiler did instead of assuming.

Verification is a tooling question interviewers love. With clang:
    clang++ -O3 -Rpass=loop-vectorize -Rpass-missed=loop-vectorize \
            -Rpass-analysis=loop-vectorize file.cpp
prints, per loop, "vectorized loop (vectorization width: 4, interleaved
count: 2)" or the exact reason it refused ("loop not vectorized: value that
could not be identified as reduction is used outside the loop", "unsafe
dependent memory operations"). GCC: -fopt-info-vec-all. And on Godbolt you
read the asm directly: vectorized arm64 loops load with `ldp q0, q1` / `ld1`
and multiply-accumulate with `fmla v0.4s, v1.4s, v2.4s` (the `.4s` = 4 floats
per register); the scalar version uses `fmadd s0, s1, s2, s0` (`s` = single
lane). On x86 you look for `vfmadd231ps ymm0` vs `ss` suffixes.

What blocks the proof? The classics, each demonstrated below:
  1. LOOP-CARRIED DEPENDENCE: out[i] depends on out[i-1] (prefix scan) --
     iterations are genuinely serial; no legal transform exists.
  2. FLOATING-POINT REDUCTION ORDER: s += a[i] is a chain through one
     accumulator. FP addition is not associative, so without -ffast-math the
     compiler must keep the exact order -- it cannot split the sum into 4
     partial sums. YOU can: write 4 accumulators explicitly (demo 2). That
     manual reassociation is both vectorizable and superscalar-friendly
     (independent chains fill the pipeline), and you accept the tiny rounding
     difference explicitly.
  3. POSSIBLE ALIASING: f(float* a, const float* b) -- if a and b might
     overlap, reordering loads/stores is unsound. Compilers either emit a
     runtime overlap check + two loop versions, or give up (complex cases).
     __restrict is your promise that they don't alias.

Everything here is measured with steady_clock and asserted only for
CORRECTNESS (bit-tolerant where reassociation changes rounding); speedups are
printed, because they are facts about this machine, not invariants.

What you will be able to do after this lesson:
    - Write reduction/elementwise loops the vectorizer accepts, and read
      -Rpass=loop-vectorize output to confirm width/interleave.
    - Break a serial FP reduction into K accumulators and justify the
      rounding trade.
    - Name the three classic vectorization blockers and fix the fixable two.
    - Read `fmla v0.4s` vs `fmadd s0` on Godbolt and say which loop you got.

Interview checkpoints:
    - "How do you know your loop vectorized?" (-Rpass flags / asm: .4s and
      q-registers vs single-lane; never 'I trust -O3')
    - "Why won't the compiler vectorize s += a[i] for floats, and what do
      you do?" (non-associativity; multiple accumulators or -ffast-math,
      and what each choice means for reproducibility)
    - "What does __restrict actually promise, and what happens if you lie?"
      (no overlap through those pointers; UB -- silently wrong results)
    - "Prefix sums look like one add per element -- why is it slow anyway?"
      (loop-carried dependence serializes at FP-add latency, ~3-4 cycles,
      regardless of how wide the machine is)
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

// ---------------------------------------------------------------------------
// Demo 1: independent elementwise loop (vectorizes) vs loop-carried
// dependence (cannot). Same instruction count per element; wildly different
// execution because one runs 4+ lanes wide and the other serializes on the
// FP-add latency chain.
// ---------------------------------------------------------------------------

// Vectorizer-friendly: out[i] = a[i]*b[i] + c. Independent iterations,
// unit stride, no aliasing (distinct vectors). clang reports:
//   "vectorized loop (vectorization width: 4, interleaved count: 2)"
void fma_elementwise(const std::vector<float>& a, const std::vector<float>& b,
                     float c, std::vector<float>& out) {
    const std::size_t n = out.size();
    for (std::size_t i = 0; i < n; ++i) out[i] = a[i] * b[i] + c;
}

// Loop-carried dependence: out[i] NEEDS out[i-1]. clang -Rpass-missed says
// "loop not vectorized" -- no transform can make serial math parallel.
void prefix_scan(const std::vector<float>& a, std::vector<float>& out) {
    const std::size_t n = out.size();
    float acc = 0.0f;
    for (std::size_t i = 0; i < n; ++i) {
        acc = acc * 0.999f + a[i];              // each step feeds the next
        out[i] = acc;
    }
}

void demo_independent_vs_dependent() {
    std::cout << "Demo 1: independent (vectorizes) vs loop-carried (serial)\n";
    constexpr std::size_t n = 4'000'000;
    std::vector<float> a(n), b(n), out1(n), out2(n);
    for (std::size_t i = 0; i < n; ++i) {
        a[i] = static_cast<float>(i % 1000) * 0.001f;
        b[i] = static_cast<float>((i * 7) % 1000) * 0.002f;
    }

    const long long us_elem = time_us([&] { fma_elementwise(a, b, 0.5f, out1); });
    const long long us_scan = time_us([&] { prefix_scan(a, out2); });

    // Correctness spot checks (exact: no reassociation happened).
    assert(out1[123] == a[123] * b[123] + 0.5f);
    assert(out1[n - 1] == a[n - 1] * b[n - 1] + 0.5f);
    assert(out2[0] == a[0]);

    std::cout << "  elementwise fma  (" << n << " floats): " << us_elem
              << " us  <- lanes run in parallel\n"
              << "  prefix scan      (" << n << " floats): " << us_scan
              << " us  <- serialized on the acc chain\n"
              << "  same ops/element; the dependence structure sets the speed\n"
              << "  verify: recompile with -Rpass=loop-vectorize and clang\n"
              << "  reports the first as vectorized, the scan as missed\n";
}

// ---------------------------------------------------------------------------
// Demo 2: the FP reduction. One accumulator = serial chain the compiler must
// preserve. Four explicit accumulators = manual reassociation the compiler
// happily vectorizes / pipelines. We assert the results agree to a relative
// tolerance -- they are NOT bit-identical, and saying why is interview gold.
// ---------------------------------------------------------------------------
float sum_single_acc(const std::vector<float>& v) {
    float s = 0.0f;
    for (const float x : v) s += x;             // must stay in this exact order
    return s;
}

float sum_four_acc(const std::vector<float>& v) {
    const std::size_t n = v.size();
    float s0 = 0, s1 = 0, s2 = 0, s3 = 0;       // 4 independent chains
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        s0 += v[i + 0];
        s1 += v[i + 1];
        s2 += v[i + 2];
        s3 += v[i + 3];
    }
    float s = (s0 + s1) + (s2 + s3);
    for (; i < n; ++i) s += v[i];               // scalar tail
    return s;
}

void demo_reduction_accumulators() {
    std::cout << "Demo 2: FP reduction -- 1 accumulator vs 4 accumulators\n";
    constexpr std::size_t n = 8'000'000;
    std::vector<float> v(n);
    for (std::size_t i = 0; i < n; ++i)
        v[i] = 0.25f + static_cast<float>(i % 97) * 0.01f;

    float r1 = 0, r4 = 0;
    const long long us1 = time_us([&] { r1 = sum_single_acc(v); });
    const long long us4 = time_us([&] { r4 = sum_four_acc(v); });

    // Analytic value (97-periodic pattern):
    //   mean = 0.25 + 0.01 * mean(0..96) = 0.25 + 0.48 = 0.73
    // At 8M floats the running total reaches ~5.8M while each addend is
    // ~0.73: the addend is only ~100x the ulp of the total, so EVERY add
    // rounds hard. Both orderings drift from the analytic value -- which one
    // drifts less is data-dependent (in expectation shorter chains round
    // less, but it is not monotone). What we can assert is a BOUND:
    const double expect = 0.73 * static_cast<double>(n);
    assert(std::fabs(r1 - expect) / expect < 5e-3);
    assert(std::fabs(r4 - expect) / expect < 5e-3);
    const float rel = std::fabs(r1 - r4) / std::fabs(r4);
    assert(rel < 5e-3f);                        // same math, rounding apart

    std::cout << "  1 accumulator: " << us1 << " us (serial dependence chain)\n"
              << "  4 accumulators: " << us4 << " us (vectorizable, "
              << "pipeline-friendly)\n"
              << "  rounding drift vs analytic: 1-acc "
              << std::fabs(r1 - expect) / expect << ", 4-acc "
              << std::fabs(r4 - expect) / expect << "\n"
              << "  the two sums agree only to ~" << rel << " -- reassociation\n"
              << "  changes rounding. That is what -ffast-math authorizes\n"
              << "  GLOBALLY; K accumulators scope the trade to one loop. (And\n"
              << "  it is why money is summed in int64 ticks or doubles, never\n"
              << "  a single float chain.)\n";
}

// ---------------------------------------------------------------------------
// Demo 3: aliasing. saxpy through raw pointers the compiler cannot prove
// distinct vs the __restrict version. Clang typically vectorizes BOTH here --
// by inserting a runtime overlap check in the first -- which is itself the
// lesson: look for "memory runtime checks" in -Rpass-analysis output, and
// know that __restrict removes the check (and becomes UB if you lie).
// ---------------------------------------------------------------------------
void saxpy_may_alias(float* y, const float* x, float a, std::size_t n) {
    for (std::size_t i = 0; i < n; ++i) y[i] = a * x[i] + y[i];
}

void saxpy_restrict(float* __restrict y, const float* __restrict x, float a,
                    std::size_t n) {
    for (std::size_t i = 0; i < n; ++i) y[i] = a * x[i] + y[i];
}

void demo_aliasing() {
    std::cout << "Demo 3: aliasing and __restrict\n";
    constexpr std::size_t n = 4'000'000;
    std::vector<float> x(n), y1(n), y2(n);
    for (std::size_t i = 0; i < n; ++i) {
        x[i] = static_cast<float>(i % 51) * 0.1f;
        y1[i] = y2[i] = 1.0f;
    }

    const long long us_may = time_us([&] { saxpy_may_alias(y1.data(), x.data(),
                                                           2.0f, n); });
    const long long us_res = time_us([&] { saxpy_restrict(y2.data(), x.data(),
                                                          2.0f, n); });

    for (std::size_t i : {std::size_t{0}, std::size_t{n / 2}, n - 1})
        assert(y1[i] == y2[i] && y1[i] == 2.0f * x[i] + 1.0f);

    std::cout << "  may-alias saxpy: " << us_may << " us (vectorized behind a "
              << "runtime overlap check)\n"
              << "  __restrict saxpy: " << us_res << " us (no check needed)\n"
              << "  the gap is small for long loops (check amortizes) and\n"
              << "  large for short hot loops -- and for loops complex enough\n"
              << "  that the compiler refuses to multi-version at all.\n"
              << "  __restrict is a PROMISE: overlapping pointers become UB\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 01: Auto-Vectorization -- and How to Prove It Happened\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_independent_vs_dependent();
    std::cout << '\n';
    curriculum::demo_reduction_accumulators();
    std::cout << '\n';
    curriculum::demo_aliasing();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Auto-vectorization is the compiler proving iterations\n"
        "     independent, then running 4-16 lanes per instruction. Verify it:\n"
        "     -Rpass=loop-vectorize (clang) / -fopt-info-vec (gcc), or read\n"
        "     the asm (fmla v0.4s / vfmadd ymm = vector; fmadd s0 = scalar).\n"
        "  2. Blockers: loop-carried dependences (mathematically serial), FP\n"
        "     reduction order (fix with K explicit accumulators, accepting a\n"
        "     rounding-order change you can bound and assert), and potential\n"
        "     aliasing (fix with __restrict -- a promise, lie = UB).\n"
        "  3. Multiple accumulators also help WITHOUT SIMD: independent chains\n"
        "     hide the 3-4 cycle FP-add latency in a superscalar pipeline.\n"
        "  4. Godbolt + remarks flags are part of the workflow, not a trick:\n"
        "     HFT interviewers expect 'I checked the vectorization report',\n"
        "     not 'I used -O3 and hoped'.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Matt Godbolt, "What Has My Compiler Done for Me Lately?" (CppCon 2017)
//   — watch a compiler turn C++ into vectorized asm and learn to read the
//   fmla/vfmadd vs scalar output this file relies on —
//   https://www.youtube.com/watch?v=bSkpMdDe4g4
// - LLVM Auto-Vectorization docs — how the loop/SLP vectorizers prove
//   independence and what -Rpass=loop-vectorize actually reports —
//   https://llvm.org/docs/Vectorizers.html
// - GCC Auto-vectorization — the -ftree-vectorize pipeline behind
//   -fopt-info-vec and why loop-carried deps block it —
//   https://gcc.gnu.org/projects/tree-ssa/vectorization.html
// - Agner Fog, "Optimizing software in C++" — restrict/aliasing, FP
//   reassociation, and multiple-accumulator latency hiding, in depth —
//   https://www.agner.org/optimize/optimizing_cpp.pdf
// =============================================================================
