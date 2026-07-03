#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <vector>

/*
Reference solution -- Day 37: latency percentiles.
percentile() uses the nearest-rank rule (idx = ceil(p/100 * n) - 1, clamped).
summarize() sorts a copy, computes the mean, and reads p50/p99/p999 via
percentile() plus the max from the sorted tail -- the honest summary of a
heavy-tailed latency distribution, where the mean hides the spikes that matter.
*/

namespace curriculum {

struct LatencyStats {
    double p50, p99, p999, max, mean;
};

double percentile(const std::vector<double>& sorted, double p) {
    if (sorted.empty()) return 0.0;
    const std::size_t n = sorted.size();
    double rank = std::ceil(p / 100.0 * static_cast<double>(n));
    std::size_t idx = rank < 1.0 ? 0 : static_cast<std::size_t>(rank) - 1;
    if (idx >= n) idx = n - 1;
    return sorted[idx];
}

LatencyStats summarize(std::vector<double> samples) {
    LatencyStats s{};
    if (samples.empty()) return s;
    std::sort(samples.begin(), samples.end());
    double sum = 0.0;
    for (double v : samples) sum += v;
    s.mean = sum / static_cast<double>(samples.size());
    s.p50 = percentile(samples, 50.0);
    s.p99 = percentile(samples, 99.0);
    s.p999 = percentile(samples, 99.9);
    s.max = samples.back();
    return s;
}

}  // namespace curriculum

static void tests() {
    using curriculum::LatencyStats;
    using curriculum::percentile;
    using curriculum::summarize;

    std::vector<double> v;
    for (int i = 1; i <= 100; ++i) v.push_back(static_cast<double>(i));
    assert(percentile(v, 50.0) == 50.0);
    assert(percentile(v, 99.0) == 99.0);
    assert(percentile(v, 100.0) == 100.0);
    assert(percentile(v, 1.0) == 1.0);

    std::vector<double> lat(999, 100.0);
    lat.push_back(9000.0);
    LatencyStats s = summarize(lat);
    assert(s.p50 == 100.0);
    assert(s.p99 == 100.0);
    assert(s.max == 9000.0);
    assert(s.mean > 108.0 && s.mean < 109.0);
    assert(s.p999 == 9000.0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
