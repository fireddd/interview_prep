#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iostream>
#include <random>
#include <string>
#include <vector>

/*
Day 36: Branch Prediction, [[likely]]/[[unlikely]], and Branchless Code
=======================================================================

A modern superscalar CPU runs a deep pipeline and speculates: at every
conditional branch it predicts the direction and executes ahead. A correct
prediction is nearly free; a *misprediction* flushes the pipeline and costs
~15-20 cycles. Predictors are excellent on regular patterns (a loop condition
that's true 999,999 times) and hopeless on data-dependent, near-random
branches -- which is exactly the shape of "is this price above the threshold?"
on live market data. That is why the same loop can run several times slower
purely because its branch is unpredictable, with identical instruction count.

You have three tools. First, structure control flow so the common case is the
fall-through and hoist unpredictable branches out of hot loops. Second, hint
the compiler's *layout* with C++20 `[[likely]]`/`[[unlikely]]`, which biases
block placement and code motion (it does not touch the hardware predictor).
Third, when a branch is genuinely random, go branchless: replace it with
arithmetic, a conditional-move, or a bitmask so there is no branch to
mispredict. Profile-Guided Optimization (PGO) automates the hinting by feeding
real branch frequencies back into the compiler. In HFT this is bread-and-butter
tail-latency work: a mispredict on the order-entry path is dead cycles at the
worst possible moment.

Topics Covered:
    1. the pipeline, speculation, and the ~15-20 cycle mispredict penalty
    2. why data-dependent branches defeat the predictor (the "sorted array"
       benchmark) and why sorting the data can speed the SAME code up
    3. [[likely]] / [[unlikely]]: layout/hinting attributes, not HW control
    4. branchless idioms: conditional move, arithmetic select, bitmask
    5. std::clamp / min / max and how compilers emit cmov for them
    6. Profile-Guided Optimization (PGO) to learn real branch weights
    7. HFT angle: predictable common-case control flow; branchless hot kernels

Expert checkpoints:
    - Explain what [[likely]] does and does NOT do (compiler layout, not the
      branch predictor unit).
    - Show why a branchless select removes the mispredict cost and when it is
      *slower* (both sides always evaluated).
    - Reproduce the "sorted vs unsorted" effect and explain it from the
      predictor's point of view.
    - Describe the PGO instrument-then-optimize build cycle.
*/


namespace curriculum {

// --- [[likely]] / [[unlikely]]: bias block layout --------------------------
// These attributes tell the optimizer which path is hot so it places the
// likely code inline (fall-through) and the unlikely code out-of-line. Ideal
// for error/slow paths in a hot function. They do NOT program the hardware
// branch predictor -- they shape the emitted instruction stream.
int process_message(int type, int payload) {
    if (type == 0) [[likely]] {          // the overwhelmingly common message
        return payload * 2;              // stays on the hot fall-through path
    } else [[unlikely]] {                // rare control/admin message
        return -payload;                 // hoisted out-of-line
    }
}

void demo_likely_hint() {
    std::cout << "Demo: [[likely]]/[[unlikely]] bias code layout\n";
    long long acc = 0;
    for (int i = 0; i < 5; ++i) acc += process_message(0, i);  // hot path
    acc += process_message(1, 100);                            // rare path
    std::cout << "  processed mixed traffic, acc=" << acc
              << " (common case laid out as fall-through)\n";
}

// --- Branch vs branchless on unpredictable data ----------------------------
// Count elements >= threshold. The branchy version mispredicts on random data;
// the branchless version turns the comparison into a 0/1 add -- no branch to
// mispredict, so its cost is independent of data order.
std::uint64_t count_branchy(const std::vector<int>& v, int threshold) {
    std::uint64_t count = 0;
    for (int x : v)
        if (x >= threshold) ++count;  // data-dependent branch -> mispredicts
    return count;
}

std::uint64_t count_branchless(const std::vector<int>& v, int threshold) {
    std::uint64_t count = 0;
    for (int x : v)
        count += static_cast<std::uint64_t>(x >= threshold);  // 0/1, no branch
    return count;
}

void demo_branchless() {
    std::cout << "Demo: branchy vs branchless on random data (predictor stress)\n";
    constexpr int n = 2'000'000;
    std::vector<int> v(n);
    std::mt19937 rng(42);
    std::uniform_int_distribution<int> dist(0, 255);
    for (int& x : v) x = dist(rng);
    const int threshold = 128;  // ~50/50 -> worst case for the predictor

    auto t0 = std::chrono::steady_clock::now();
    volatile std::uint64_t cb = count_branchy(v, threshold);
    auto t1 = std::chrono::steady_clock::now();
    volatile std::uint64_t cl = count_branchless(v, threshold);
    auto t2 = std::chrono::steady_clock::now();

    std::cout << "  branchy    = " << cb << " time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count()
              << " us (mispredicts on ~50/50 data)\n";
    std::cout << "  branchless = " << cl << " time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t2 - t1).count()
              << " us (no data-dependent branch)\n";
}

// --- The classic "sorted array" effect: SAME code, faster on sorted data ---
// Sorting makes the branch predictable (a long run of false, then a long run
// of true), so the identical branchy loop speeds up dramatically -- proof the
// cost was mispredictions, not the comparison itself.
void demo_sorted_effect() {
    std::cout << "Demo: sorting the DATA speeds up the SAME branchy loop\n";
    constexpr int n = 2'000'000;
    std::vector<int> v(n);
    std::mt19937 rng(7);
    std::uniform_int_distribution<int> dist(0, 255);
    for (int& x : v) x = dist(rng);

    auto t0 = std::chrono::steady_clock::now();
    volatile std::uint64_t unsorted = count_branchy(v, 128);
    auto t1 = std::chrono::steady_clock::now();
    std::sort(v.begin(), v.end());
    auto t2 = std::chrono::steady_clock::now();
    volatile std::uint64_t sorted = count_branchy(v, 128);
    auto t3 = std::chrono::steady_clock::now();

    std::cout << "  unsorted branchy time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count()
              << " us  sorted branchy time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t3 - t2).count()
              << " us (same code; predictor loves the sorted runs)\n";
    std::cout << "  counts match: " << (unsorted == sorted) << '\n';
}

// --- Branchless select and clamp -------------------------------------------
// A conditional-move select evaluates both sides and picks with no branch.
// std::clamp/min/max typically compile to cmov. Caveat: branchless always
// pays for both sides -- a win only when the branch is unpredictable or the
// bodies are cheap.
int select_branchless(bool cond, int a, int b) {
    // Compiles to a cmov: mask-free, branch-free selection.
    return cond ? a : b;  // with cheap arms the optimizer emits cmov, not a jump
}

void demo_select_and_clamp() {
    std::cout << "Demo: branchless select and std::clamp (cmov territory)\n";
    int px = 137;
    std::cout << "  select_branchless(px>100, 1, -1) = "
              << select_branchless(px > 100, 1, -1) << '\n';
    std::cout << "  std::clamp(px, 0, 100) = " << std::clamp(px, 0, 100)
              << " (bounds a value with no unpredictable branch)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 36: Branch Prediction, [[likely]], and Branchless Code\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_likely_hint();
    curriculum::demo_branchless();
    curriculum::demo_sorted_effect();
    curriculum::demo_select_and_clamp();

    std::cout << "\nPROFILE-GUIDED OPTIMIZATION (build cycle)\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1) g++ -O2 -fprofile-generate prog.cpp -o prog   # instrument\n";
    std::cout << "  2) ./prog <representative workload>              # collect\n";
    std::cout << "  3) g++ -O2 -fprofile-use prog.cpp -o prog        # optimize\n";
    std::cout << "  PGO learns real branch weights -- automating [[likely]] hints.\n";

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. A mispredict flushes the pipeline (~15-20 cycles); regular\n";
    std::cout << "     branches are nearly free, random ones are expensive.\n";
    std::cout << "  2. [[likely]]/[[unlikely]] bias code LAYOUT, not the hardware\n";
    std::cout << "     predictor -- use them for error/slow paths.\n";
    std::cout << "  3. Branchless (arithmetic/cmov/mask) removes the mispredict cost\n";
    std::cout << "     but always pays for both arms -- a win only when unpredictable.\n";
    std::cout << "  4. The sorted-array effect proves the cost is misprediction:\n";
    std::cout << "     identical code runs faster on predictable data.\n";
    std::cout << "  5. PGO feeds real branch frequencies back into the compiler.\n";
    std::cout << "  6. HFT: predictable common-case flow; branchless hot kernels.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — [[likely]] / [[unlikely]] attributes: they bias block
//   layout and code motion, NOT the hardware branch predictor.
//   https://en.cppreference.com/w/cpp/language/attributes/likely
// - Agner Fog — "The microarchitecture of Intel, AMD and VIA CPUs" (PDF): how
//   branch predictors work and the misprediction penalty.
//   https://www.agner.org/optimize/microarchitecture.pdf
// - Stack Overflow — "Why is processing a sorted array faster than processing
//   an unsorted array?": the canonical branch-prediction demonstration.
//   https://stackoverflow.com/questions/11227809/why-is-processing-a-sorted-array-faster-than-processing-an-unsorted-array
// =============================================================================
