#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <numeric>
#include <vector>

/*
Solution - Day 24: Algorithms and Numeric
==========================================
Complete, working implementation.
*/


namespace curriculum {

struct LatencyReport {
    double mean;
    int p50;
    int p99;
    std::size_t kept;   // count after dropping outliers
};

LatencyReport analyze(std::vector<int> samples, int outlier_threshold) {
    LatencyReport r{};
    const std::size_t n = samples.size();

    // Mean with accumulate (use a wide accumulator to avoid int overflow).
    long long total = std::accumulate(samples.begin(), samples.end(), 0LL);
    r.mean = static_cast<double>(total) / static_cast<double>(n);

    // p50: place the median element without sorting everything.
    auto mid = samples.begin() + n / 2;
    std::nth_element(samples.begin(), mid, samples.end());
    r.p50 = *mid;

    // p99: same trick at the 99th-percentile index.
    auto p99_it = samples.begin() + static_cast<std::ptrdiff_t>(n * 99 / 100);
    std::nth_element(samples.begin(), p99_it, samples.end());
    r.p99 = *p99_it;

    // Drop outliers with the erase-remove idiom.
    samples.erase(
        std::remove_if(samples.begin(), samples.end(),
                       [&](int x) { return x > outlier_threshold; }),
        samples.end());
    r.kept = samples.size();
    return r;
}

}  // namespace curriculum


static void tests() {
    using curriculum::analyze;

    // sorted view: 1 2 3 4 5 6 7 8 9 100 ; n=10, sum=145
    std::vector<int> samples{5, 3, 8, 1, 9, 2, 7, 4, 6, 100};
    auto r = analyze(samples, 50);

    assert(r.mean == 14.5);          // 145 / 10
    assert(r.p50 == 6);              // index 5 of sorted
    assert(r.p99 == 100);            // index 9 of sorted
    assert(r.kept == 9);             // drop the single outlier (100 > 50)

    // Cross-check p99 against a fully-sorted copy (independent method).
    std::vector<int> sorted = samples;
    std::sort(sorted.begin(), sorted.end());
    int check = sorted[sorted.size() * 99 / 100];
    assert(check == r.p99);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
