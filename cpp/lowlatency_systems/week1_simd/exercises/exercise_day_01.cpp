#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <vector>

/*
Exercise -- Day 01: write vectorizer-friendly loops
===================================================

Fill in the three functions so the asserts pass, then PROVE your work outside
this file: recompile with
    g++ -std=c++20 -O3 -Rpass=loop-vectorize -Rpass-missed=loop-vectorize \
        -c exercise_day_01.cpp -o /dev/null
and check that sum_four_acc's inner loop and saxpy_restrict vectorize while
prefix_decay is reported missed (it cannot vectorize -- know why).

sum_four_acc(v): sum all floats using FOUR independent accumulators
  (s0..s3 over i, i+1, i+2, i+3), combined as (s0+s1)+(s2+s3), plus a scalar
  tail. This is manual reassociation: it changes rounding order, which the
  test bounds rather than compares exactly.

saxpy_restrict(y, x, a, n): y[i] = a*x[i] + y[i] with __restrict on both
  pointers. (The point is the SIGNATURE -- write it, and say aloud what you
  just promised the compiler.)

prefix_decay(a, out): out[i] = out[i-1] * 0.5f + a[i] (out[-1] treated as 0).
  Implement it straightforwardly. It will NOT vectorize; the exercise is
  recognizing a loop-carried dependence when you write one.

Quiz:
Q1: Why can't the compiler do the 4-accumulator split itself at -O2?
A1: FP addition is non-associative; reordering changes results, so without
    -ffast-math the compiler must preserve the serial chain. You may opt in
    per-loop by writing the accumulators yourself.
Q2: What exactly does __restrict promise, and what if it's violated?
A2: that for this pointer's lifetime, no other pointer accesses the same
    objects (no overlap). Violating it is UB -- typically silently wrong
    vectorized results, no crash.
Q3: -Rpass-missed says "loop not vectorized: value used outside the loop".
    What pattern is that, usually?
A3: a reduction the vectorizer can't prove or a loop-carried value (like
    prefix_decay's out[i-1]) escaping the iteration -- serial by nature.
*/

namespace curriculum {

float sum_four_acc(const std::vector<float>& v) {
    // TODO(you): 4 independent accumulator chains + scalar tail.
    (void)v;
    return -1.0f;
}

void saxpy_restrict(float* __restrict y, const float* __restrict x, float a,
                    std::size_t n) {
    // TODO(you): y[i] = a * x[i] + y[i]
    (void)y; (void)x; (void)a; (void)n;
}

void prefix_decay(const std::vector<float>& a, std::vector<float>& out) {
    // TODO(you): out[i] = out[i-1] * 0.5f + a[i], out[-1] == 0.
    (void)a; (void)out;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) sum_four_acc: bounded against a double-precision reference.
    {
        constexpr std::size_t n = 1'000'000;
        std::vector<float> v(n);
        double ref = 0.0;
        for (std::size_t i = 0; i < n; ++i) {
            v[i] = 0.25f + static_cast<float>(i % 97) * 0.01f;
            ref += static_cast<double>(v[i]);
        }
        const float s = sum_four_acc(v);
        assert(std::fabs(s - ref) / ref < 1e-3);
    }

    // 2) saxpy_restrict: exact (no reassociation in an elementwise loop).
    {
        constexpr std::size_t n = 10'000;
        std::vector<float> x(n), y(n);
        for (std::size_t i = 0; i < n; ++i) {
            x[i] = static_cast<float>(i % 13);
            y[i] = 1.0f;
        }
        saxpy_restrict(y.data(), x.data(), 2.0f, n);
        for (std::size_t i : {std::size_t{0}, n / 2, n - 1})
            assert(y[i] == 2.0f * x[i] + 1.0f);
    }

    // 3) prefix_decay: exact serial recurrence.
    {
        std::vector<float> a{1.0f, 2.0f, 3.0f, 4.0f};
        std::vector<float> out(4);
        prefix_decay(a, out);
        assert(out[0] == 1.0f);
        assert(out[1] == 1.0f * 0.5f + 2.0f);
        assert(out[2] == out[1] * 0.5f + 3.0f);
        assert(out[3] == out[2] * 0.5f + 4.0f);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
