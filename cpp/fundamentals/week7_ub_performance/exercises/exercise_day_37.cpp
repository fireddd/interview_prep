#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstddef>
#include <cstdio>
#include <vector>

/*
Exercise -- Day 37: percentiles, the honest summary of a latency distribution
=============================================================================

Implement the two stubs so the asserts pass. Study
content/day_37_measuring_latency.cpp first.

percentile(sorted, p): nearest-rank percentile of an ALREADY-SORTED vector.
  The p-th percentile is the smallest sample whose rank covers p% of the data:
  idx = ceil(p/100 * n) - 1, clamped to [0, n-1]; return sorted[idx].

summarize(samples): sort a COPY, then fill LatencyStats with
  p50, p99, p999 (99.9th), max, and mean.

Why this matters: an interviewer who asks "report the latency of this path" is
testing whether you know the mean hides the tail. p99.9 and max are the numbers
that decide whether an HFT path is acceptable.

Quiz:
Q1: Why report p99.9 and max instead of the mean?
A1: latency is heavy-tailed; a low mean can coexist with rare multi-microsecond
    spikes on exactly the packets that matter. The tail percentiles expose them.
Q2: Why must a microbenchmark of the timed code use an optimization barrier?
A2: at -O2 the optimizer deletes any computation whose result is never observed,
    so an unbarriered loop measures nothing (reports ~0 ns). do_not_optimize /
    clobber_memory force the work to be kept.
Q3: On ARM the cycle counter runs at ~24 MHz (~41 ns/tick). How do you time a
    5 ns operation with it?
A3: amortize -- run the op N times between two counter reads and divide by N, so
    the per-op time is far below one tick's resolution yet still measurable.
*/

namespace curriculum {

struct LatencyStats {
    double p50, p99, p999, max, mean;
};

// Nearest-rank percentile of an already-sorted, non-empty vector.
double percentile(const std::vector<double>& sorted, double p) {
    // TODO(you): idx = ceil(p/100 * n) - 1, clamp to [0, n-1], return sorted[idx].
    (void)p;
    return sorted.empty() ? 0.0 : sorted.front();  // wrong on purpose
}

// Sort a copy and summarize. Fills p50/p99/p999/max/mean.
LatencyStats summarize(std::vector<double> samples) {
    // TODO(you): sort samples; compute mean; use percentile() for p50/p99/p999;
    // max is the last element after sorting.
    (void)samples;
    return LatencyStats{};  // wrong on purpose
}

}  // namespace curriculum

static void tests() {
    using curriculum::LatencyStats;
    using curriculum::percentile;
    using curriculum::summarize;

    // percentile() on 1..100 (sorted): nearest-rank p-th value is p itself.
    std::vector<double> v;
    for (int i = 1; i <= 100; ++i) v.push_back(static_cast<double>(i));
    assert(percentile(v, 50.0) == 50.0);
    assert(percentile(v, 99.0) == 99.0);
    assert(percentile(v, 100.0) == 100.0);
    assert(percentile(v, 1.0) == 1.0);

    // summarize() on a heavy-tailed sample: 999 values at 100 ns + one 9000 ns
    // spike. Mean is dragged up ~9 ns, but p50 stays 100 and max exposes the spike.
    std::vector<double> lat(999, 100.0);
    lat.push_back(9000.0);
    LatencyStats s = summarize(lat);
    assert(s.p50 == 100.0);
    assert(s.p99 == 100.0);       // 99th percentile still in the flat body
    assert(s.max == 9000.0);      // the tail is visible
    assert(s.mean > 108.0 && s.mean < 109.0);  // ~108.9, dragged up by the spike
    assert(s.p999 == 9000.0);     // 99.9th (rank 1000 of 1000) catches the spike
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
