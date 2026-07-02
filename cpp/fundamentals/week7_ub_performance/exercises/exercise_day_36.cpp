#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <string>
#include <vector>

/*
Exercise - Day 36: Branch Prediction and Branchless Code
========================================================

Problem:
    Build a market-data filter kernel two ways. The tests check that both
    kernels compute the SAME correct result (and that sorting the input does
    not change the result) -- correctness, not timing.

      1. sum_above_branchy(v, threshold)
         Sum all elements >= threshold using an if-branch. On ~50/50 random
         data this mispredicts constantly (but the RESULT is what we test).

      2. sum_above_branchless(v, threshold)
         Same result with NO data-dependent branch: multiply each element by
         the 0/1 boolean of the comparison and accumulate.

      3. clamp_price(px, lo, hi)
         Clamp using std::clamp (compiles to cmov, no unpredictable branch).

      4. classify(type): a hot dispatcher where type==0 dominates. Return 1 for
         type==0, -1 otherwise. Annotate the common case with [[likely]] and the
         rare case with [[unlikely]].

Instructions:
    1. Fill in the TODO blocks.
    2. Compile clean; build at -O2 for meaningful timings if you profile.
    3. See solutions/solution_day_36.cpp only after attempting it.

Quiz:
Q1: What exactly do [[likely]] and [[unlikely]] do?
A1: They hint the OPTIMIZER about block frequency so it lays out the likely path
    as the fall-through and moves the unlikely path out-of-line. They improve
    code layout / I-cache locality; they do not program the hardware branch
    predictor unit.

Q2: When is branchless code SLOWER than a branch?
A2: When the branch is highly predictable (near-0% mispredict) and one arm is
    expensive: branchless evaluates BOTH arms every iteration, so you pay for
    work the predicted branch would have skipped.

Q3: Why does sorting the input speed up the identical branchy loop?
A3: Sorting groups the comparison outcomes into long true/false runs, which the
    predictor learns almost perfectly, collapsing the mispredict rate -- proof
    that the original cost was misprediction, not the comparison itself.
*/


namespace curriculum {

// TODO 1: branchy sum of elements >= threshold.
std::uint64_t sum_above_branchy(const std::vector<int>& /*v*/, int /*threshold*/) {
    // TODO(you): accumulate x when x >= threshold using an if.
    return 0;
}

// TODO 2: branchless equivalent (0/1 multiply, no data-dependent branch).
std::uint64_t sum_above_branchless(const std::vector<int>& /*v*/, int /*threshold*/) {
    // TODO(you): accumulate x * (x >= threshold) with no if.
    return 0;
}

// TODO 3: clamp via std::clamp (cmov).
int clamp_price(int /*px*/, int /*lo*/, int /*hi*/) {
    // TODO(you): return std::clamp(px, lo, hi).
    return 0;
}

// TODO 4: hot dispatcher with layout hints. Return 1 for type==0, else -1.
int classify(int /*type*/) {
    // TODO(you): use [[likely]]/[[unlikely]] and return 1 / -1.
    return 0;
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
