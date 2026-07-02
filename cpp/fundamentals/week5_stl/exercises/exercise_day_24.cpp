#include <algorithm>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <numeric>
#include <vector>

/*
Exercise - Day 24: Algorithms and Numeric
==========================================

Problem:
    Given a vector of trade latencies (microseconds), compute a latency report
    WITHOUT fully sorting the data:
      - the mean via std::accumulate (use a wide accumulator to avoid overflow),
      - p50 (median) via std::nth_element at index n/2 (O(n) average),
      - p99 via std::nth_element at index n*99/100,
      - then drop all outliers strictly above a threshold using the
        erase-remove idiom, and report how many samples remain.

Quiz:
Q1: Why prefer nth_element over sort for a single percentile?
A1: nth_element is O(n) average and only positions the k-th element (partitioning
    the rest), while a full sort is O(n log n) and does far more work than needed.

Q2: Why does std::remove not shrink the container, and what completes the job?
A2: algorithms only have iterators, not the container, so remove() compacts kept
    elements and returns the new logical end; container.erase(newEnd, end) frees the tail.

Q3: When is std::reduce preferable to std::accumulate?
A3: when the op is associative+commutative and you want the freedom to reorder or
    parallelize; accumulate is strictly left-to-right (matters for floats/strings).

Fill in the TODO blocks so tests() passes, then compare with the solution file.
*/


namespace curriculum {

struct LatencyReport {
    double mean;
    int p50;
    int p99;
    std::size_t kept;   // count after dropping outliers
};

// Percentiles via nth_element, mean via accumulate, outlier trim via erase-remove.
LatencyReport analyze(std::vector<int> samples, int outlier_threshold) {
    LatencyReport r{};
    // TODO(you):
    //   1. r.mean  = accumulate(...) / n     (accumulate into a long long)
    //   2. r.p50   = element at index n/2      via nth_element
    //   3. r.p99   = element at index n*99/100 via nth_element
    //   4. erase-remove everything > outlier_threshold; r.kept = remaining size
    (void)samples;
    (void)outlier_threshold;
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
