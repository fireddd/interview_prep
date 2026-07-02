#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <random>
#include <string>
#include <vector>

/*
Exercise - Day 36: Branch Prediction and Branchless Code
========================================================

Problem:
    Build a market-data filter kernel two ways and measure the predictor's
    effect.

      1. sum_above_branchy(v, threshold)
         Sum all elements >= threshold using an if-branch. On ~50/50 random
         data this mispredicts constantly.

      2. sum_above_branchless(v, threshold)
         Same result with NO data-dependent branch: multiply each element by
         the 0/1 boolean of the comparison and accumulate.

      3. clamp_price(px, lo, hi)
         Clamp using std::clamp (compiles to cmov, no unpredictable branch).

      4. classify(type): a hot dispatcher where type==0 dominates. Annotate the
         common case with [[likely]] and the rare case with [[unlikely]].

      5. Demonstrate the "sorted array" effect: run sum_above_branchy on random
         data, then on the SAME data sorted, and show the identical code speeds
         up because the branch became predictable.

Instructions:
    1. Fill in the TODO blocks.
    2. Compile clean; build at -O2 for meaningful timings.
    3. Compare with solution_demo() only after attempting it.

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
std::uint64_t sum_above_branchy(const std::vector<int>& v, int threshold) {
    std::uint64_t s = 0;
    for (int x : v)
        if (x >= threshold) s += static_cast<std::uint64_t>(x);
    return s;
}

// TODO 2: branchless equivalent (0/1 multiply, no data-dependent branch).
std::uint64_t sum_above_branchless(const std::vector<int>& v, int threshold) {
    std::uint64_t s = 0;
    for (int x : v)
        s += static_cast<std::uint64_t>(x) * static_cast<std::uint64_t>(x >= threshold);
    return s;
}

// TODO 3: clamp via std::clamp (cmov).
int clamp_price(int px, int lo, int hi) {
    return std::clamp(px, lo, hi);
}

// TODO 4: hot dispatcher with layout hints.
int classify(int type) {
    if (type == 0) [[likely]] {
        return 1;   // common: normal tick
    } else [[unlikely]] {
        return -1;  // rare: control message
    }
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 36: Branch Prediction and Branchless Code\n";
    std::cout << "  - Implement branchy and branchless sums; confirm equal results.\n";
    std::cout << "  - Annotate the hot dispatcher with [[likely]]/[[unlikely]].\n";
    std::cout << "  - Show the same branchy loop speeds up on sorted data.\n";
}

void solution_demo() {
    using namespace curriculum;
    constexpr int n = 1'000'000;
    std::vector<int> v(n);
    std::mt19937 rng(123);
    std::uniform_int_distribution<int> dist(0, 255);
    for (int& x : v) x = dist(rng);
    const int threshold = 128;

    auto t0 = std::chrono::steady_clock::now();
    std::uint64_t sb = sum_above_branchy(v, threshold);
    auto t1 = std::chrono::steady_clock::now();
    std::uint64_t sl = sum_above_branchless(v, threshold);
    auto t2 = std::chrono::steady_clock::now();

    std::cout << "  branchy sum    = " << sb << " time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count()
              << " us\n";
    std::cout << "  branchless sum = " << sl << " time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t2 - t1).count()
              << " us  (equal? " << std::boolalpha << (sb == sl) << ")\n";

    // Sorted-array effect: identical code, predictable data.
    auto t3 = std::chrono::steady_clock::now();
    std::uint64_t unsorted = sum_above_branchy(v, threshold);
    auto t4 = std::chrono::steady_clock::now();
    std::sort(v.begin(), v.end());
    std::uint64_t sorted = sum_above_branchy(v, threshold);
    auto t5 = std::chrono::steady_clock::now();
    std::cout << "  unsorted branchy time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t4 - t3).count()
              << " us  sorted branchy time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t5 - t4).count()
              << " us  (equal? " << (unsorted == sorted) << ")\n";

    std::cout << "  clamp_price(150,0,100) = " << clamp_price(150, 0, 100)
              << "  classify(0)=" << classify(0) << " classify(9)=" << classify(9)
              << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
