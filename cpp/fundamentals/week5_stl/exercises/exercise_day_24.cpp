#include <algorithm>
#include <cstddef>
#include <iostream>
#include <numeric>
#include <string>
#include <vector>

/*
Exercise - Day 24: Algorithms and Numeric
==========================================

Problem:
    Given a vector of trade latencies (microseconds), compute a latency report
    WITHOUT fully sorting the data:
      - p50 and p99 via std::nth_element (O(n) average, not O(n log n)),
      - the mean via std::accumulate,
      - drop all outliers above a threshold using the erase-remove idiom.
    Then verify p99 with a second, independent method.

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

Fill in the TODO blocks, then compare with solution_demo().
*/


namespace curriculum {

struct LatencyReport {
    double mean;
    int p50;
    int p99;
    std::size_t kept;   // count after dropping outliers
};

// Reference solution: percentiles via nth_element, mean via accumulate,
// outlier trim via erase-remove.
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


void todo_practice() {
    std::cout << "TODO practice for Day 24: Algorithms and Numeric\n";
    std::cout << "  - Compute p50/p99 with nth_element (no full sort).\n";
    std::cout << "  - Trim outliers with the erase-remove idiom.\n";
    std::cout << "  - Cross-check p99 against a fully-sorted copy.\n";
}

void solution_demo() {
    std::cout << "Reference solution demo:\n";
    std::vector<int> samples{5, 3, 8, 1, 9, 2, 7, 4, 6, 100};  // 100 is an outlier
    auto r = curriculum::analyze(samples, 50);
    std::cout << "  mean=" << r.mean << " p50=" << r.p50
              << " p99=" << r.p99 << " kept=" << r.kept << '\n';

    // Independent verification of p99 via a full sort.
    std::vector<int> sorted = samples;
    std::sort(sorted.begin(), sorted.end());
    int check = sorted[sorted.size() * 99 / 100];
    std::cout << "  p99 cross-check (sorted)=" << check
              << " matches=" << std::boolalpha << (check == r.p99) << '\n';
}

int main() {
    todo_practice();
    std::cout << '\n';
    solution_demo();
    return 0;
}
