// Solution - Day 40: Parallel Map-Reduce
// =======================================
// Reference implementation for exercise_day_40.cpp. Standalone; compiles, runs,
// prints "All tests passed."
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_40.cpp -o s40 -pthread && ./s40

#include <algorithm>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

namespace curriculum {

// Single-threaded reference: map v -> v*v, reduce with +.
long long sequential_sum_of_squares(const std::vector<long long>& in) {
    long long acc = 0;
    for (long long v : in) acc += v * v;
    return acc;
}

// Parallel: split [0, n) into n_threads disjoint chunks. Each worker maps+reduces
// its chunk into a PRIVATE partial (no shared state); the main thread sums the
// partials. Addition is associative, so any chunk split yields the same total.
long long parallel_sum_of_squares(const std::vector<long long>& in, int n_threads) {
    const std::size_t n = in.size();
    if (n_threads < 1) n_threads = 1;
    const std::size_t workers = static_cast<std::size_t>(n_threads);

    std::vector<long long> partials(workers, 0);
    std::vector<std::thread> threads;
    threads.reserve(workers);
    const std::size_t span = (n + workers - 1) / workers;   // ceil-divide

    for (std::size_t t = 0; t < workers; ++t) {
        const std::size_t lo = std::min(t * span, n);
        const std::size_t hi = std::min(lo + span, n);
        threads.emplace_back([&in, &partials, t, lo, hi] {
            long long local = 0;
            for (std::size_t i = lo; i < hi; ++i) local += in[i] * in[i];
            partials[t] = local;   // each thread writes its own slot only
        });
    }
    for (auto& th : threads) th.join();

    long long total = 0;
    for (long long p : partials) total += p;   // single-threaded merge
    return total;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1. Known small vector: sum of squares of 1..10 = 385.
    const std::vector<long long> in = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10};
    const long long ref = sequential_sum_of_squares(in);
    assert(ref == 385);
    assert(parallel_sum_of_squares(in, 4) == ref);    // 10 not divisible by 4
    assert(parallel_sum_of_squares(in, 3) == ref);    // uneven chunks
    assert(parallel_sum_of_squares(in, 1) == ref);    // degenerate: one worker
    assert(parallel_sum_of_squares(in, 16) == ref);   // more workers than items

    // 2. Empty input reduces to the identity (0) for any worker count.
    const std::vector<long long> empty;
    assert(parallel_sum_of_squares(empty, 4) == 0);
    assert(parallel_sum_of_squares(empty, 1) == 0);

    // 3. Larger deterministic vector: parallel must equal the serial reference.
    std::vector<long long> big;
    big.reserve(1000);
    for (int i = 0; i < 1000; ++i) big.push_back(i % 100);
    const long long big_ref = sequential_sum_of_squares(big);
    for (int nt : {1, 2, 3, 7, 8, 13, 64})
        assert(parallel_sum_of_squares(big, nt) == big_ref);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
