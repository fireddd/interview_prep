#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <vector>

/*
Reference solution -- Day 01: vectorizer-friendly loops.
sum_four_acc reassociates the reduction into 4 independent chains (the manual
version of what -ffast-math would authorize); saxpy_restrict promises
non-overlap so no runtime alias check is needed; prefix_decay is honestly
serial -- each iteration consumes the previous one's result.
Verify with -O3 -Rpass=loop-vectorize -Rpass-missed=loop-vectorize.
*/

namespace curriculum {

float sum_four_acc(const std::vector<float>& v) {
    const std::size_t n = v.size();
    float s0 = 0, s1 = 0, s2 = 0, s3 = 0;
    std::size_t i = 0;
    for (; i + 4 <= n; i += 4) {
        s0 += v[i + 0];
        s1 += v[i + 1];
        s2 += v[i + 2];
        s3 += v[i + 3];
    }
    float s = (s0 + s1) + (s2 + s3);
    for (; i < n; ++i) s += v[i];
    return s;
}

void saxpy_restrict(float* __restrict y, const float* __restrict x, float a,
                    std::size_t n) {
    for (std::size_t i = 0; i < n; ++i) y[i] = a * x[i] + y[i];
}

void prefix_decay(const std::vector<float>& a, std::vector<float>& out) {
    float prev = 0.0f;
    for (std::size_t i = 0; i < a.size(); ++i) {
        prev = prev * 0.5f + a[i];      // loop-carried: serial by nature
        out[i] = prev;
    }
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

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
