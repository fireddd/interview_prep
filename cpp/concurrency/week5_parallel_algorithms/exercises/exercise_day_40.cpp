// Exercise - Day 40: Parallel Map-Reduce
// ======================================
// Implement parallel_sum_of_squares() so it matches the single-threaded
// reference. Study content/day_40_map_reduce.cpp first, then implement from
// memory. Reference answer: solutions/solution_day_40.cpp.
//   clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_40.cpp -o e40 -pthread && ./e40
//
// Problem: compute sum of v*v over a vector using n_threads. Map each element to
// its square (embarrassingly parallel) and reduce with +. Split the range into
// n_threads DISJOINT chunks; each worker keeps a PRIVATE partial for its chunk
// (no shared accumulator, no locks on the hot path); the main thread sums the
// partials. Because + is associative, any chunk split gives the same total.
//
// The stub returns a wrong sentinel, so tests() FAILS until you implement it.
//
// Quiz:
// Q1: Why must the reduce operation be associative to parallelize it?
// A1: Parallel reduction combines disjoint chunks in an arbitrary grouping/order.
//     Only if (a op b) op c == a op (b op c) does every grouping give the same
//     result; otherwise the answer depends on how threads happened to split.
// Q2: Give a concrete op that is NOT associative and breaks parallel reduce.
// A2: Floating-point addition: with a=1e16, b=-1e16, c=1, (a+b)+c == 1 but
//     a+(b+c) == 0. A parallel FP sum can wobble per run. Fixes: fixed reduction
//     order, a wider accumulator / Kahan summation, or integer "cents".
// Q3: Why give each worker a private partial and merge once, instead of every
//     worker adding into one shared std::atomic total?
// A3: A shared atomic on the hot path serializes every add (cache-line
//     contention). Private partials touch thread-local memory at full speed; the
//     single final merge over n_threads values is negligible.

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

long long parallel_sum_of_squares(const std::vector<long long>& in, int n_threads) {
    // TODO(you): split [0, in.size()) into n_threads disjoint chunks (ceil-divide
    // the span; clamp lo/hi to size so an uneven or oversized n_threads is safe).
    // Launch one std::thread per chunk, each summing v*v over its chunk into its
    // OWN slot of a std::vector<long long> partials(n_threads). Join all, then
    // return the sum of partials. Empty input must return 0.
    (void)in; (void)n_threads;
    return -1;   // wrong sentinel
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
