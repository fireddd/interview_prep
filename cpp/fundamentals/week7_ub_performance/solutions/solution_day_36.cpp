#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <string>
#include <vector>

/*
Solution - Day 36: Branch Prediction and Branchless Code
========================================================
Complete implementation. Build:
  clang++ -std=c++20 -Wall -Wextra -O2 solution_day_36.cpp -o day36
Tests check correctness (identical, correct sums), not timing.
*/


namespace curriculum {

std::uint64_t sum_above_branchy(const std::vector<int>& v, int threshold) {
    std::uint64_t s = 0;
    for (int x : v)
        if (x >= threshold) s += static_cast<std::uint64_t>(x);
    return s;
}

std::uint64_t sum_above_branchless(const std::vector<int>& v, int threshold) {
    std::uint64_t s = 0;
    for (int x : v)
        s += static_cast<std::uint64_t>(x) *
             static_cast<std::uint64_t>(x >= threshold);
    return s;
}

int clamp_price(int px, int lo, int hi) {
    return std::clamp(px, lo, hi);
}

int classify(int type) {
    if (type == 0) [[likely]] {
        return 1;   // common: normal tick
    } else [[unlikely]] {
        return -1;  // rare: control message
    }
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Deterministic data set with a known answer.
    constexpr int n = 100'000;
    std::vector<int> v(n);
    std::mt19937 rng(123);
    std::uniform_int_distribution<int> dist(0, 255);
    std::uint64_t expected = 0;
    const int threshold = 128;
    for (int& x : v) {
        x = dist(rng);
        if (x >= threshold) expected += static_cast<std::uint64_t>(x);
    }

    // Both kernels compute the same, correct total.
    std::uint64_t sb = sum_above_branchy(v, threshold);
    std::uint64_t sl = sum_above_branchless(v, threshold);
    assert(sb == expected);
    assert(sl == expected);
    assert(sb == sl);

    // Sorted-array effect: identical code, same result on sorted data.
    std::vector<int> sorted = v;
    std::sort(sorted.begin(), sorted.end());
    assert(sum_above_branchy(sorted, threshold) == expected);

    // Small hand-checked case.
    std::vector<int> small{1, 200, 50, 130, 128, 127};
    assert(sum_above_branchy(small, 128) == 200u + 130u + 128u);
    assert(sum_above_branchless(small, 128) == 200u + 130u + 128u);

    // clamp_price.
    assert(clamp_price(150, 0, 100) == 100);
    assert(clamp_price(-5, 0, 100) == 0);
    assert(clamp_price(42, 0, 100) == 42);

    // classify.
    assert(classify(0) == 1);
    assert(classify(9) == -1);
    assert(classify(-3) == -1);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
