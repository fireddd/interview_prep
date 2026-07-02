#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>
#include <thread>
#include <vector>

/*
Solution - Day 35: Cache-Friendly Data Layout
=============================================
Complete implementation. Build:
  clang++ -std=c++20 -Wall -Wextra -O2 solution_day_35.cpp -o day35
Tests check correctness and layout facts, not wall-clock timing.
*/


namespace curriculum {

constexpr std::size_t kLine =
#ifdef __cpp_lib_hardware_interference_size
    std::hardware_destructive_interference_size;
#else
    64;
#endif

constexpr int kRaceIters = 100'000;

struct HotStatsBad {
    std::atomic<std::uint64_t> a{0};
    std::atomic<std::uint64_t> b{0};
};

struct HotStatsGood {
    alignas(kLine) std::atomic<std::uint64_t> a{0};
    alignas(kLine) std::atomic<std::uint64_t> b{0};
};

template <class Stats>
void race(Stats& s) {
    std::thread ta([&] {
        for (int i = 0; i < kRaceIters; ++i)
            s.a.fetch_add(1, std::memory_order_relaxed);
    });
    std::thread tb([&] {
        for (int i = 0; i < kRaceIters; ++i)
            s.b.fetch_add(1, std::memory_order_relaxed);
    });
    ta.join();
    tb.join();
}

struct RecordAoS {
    double price;
    std::uint32_t size;
    std::uint32_t venue;
};

std::uint64_t sum_field_aos(const std::vector<RecordAoS>& v) {
    std::uint64_t s = 0;
    for (const auto& r : v) s += r.size;  // strided: skips price+venue
    return s;
}

struct RecordsSoA {
    std::vector<double> price;
    std::vector<std::uint32_t> size;
    std::vector<std::uint32_t> venue;
};

std::uint64_t sum_field_soa(const RecordsSoA& v) {
    std::uint64_t s = 0;
    for (std::uint32_t sz : v.size) s += sz;  // dense contiguous scan
    return s;
}

struct RecordBad {  // char, double, char -> padding around the double
    char flag;
    double px;
    char venue;
};

struct RecordGood {  // double first, chars pack together
    double px;
    char flag;
    char venue;
};

std::size_t tight_sizeof() { return sizeof(RecordGood); }

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Correctness: each counter ends at exactly kRaceIters (layout-independent).
    HotStatsGood good;
    race(good);
    assert(good.a.load() == static_cast<std::uint64_t>(kRaceIters));
    assert(good.b.load() == static_cast<std::uint64_t>(kRaceIters));

    // Layout: the Good version separates the counters onto distinct cache lines.
    auto sep = reinterpret_cast<const char*>(&good.b) -
               reinterpret_cast<const char*>(&good.a);
    assert(static_cast<std::size_t>(sep) >= kLine);

    // AoS and SoA column scans agree on the known sum 0+1+...+(n-1).
    constexpr int n = 1000;
    const std::uint64_t expected = static_cast<std::uint64_t>(n) * (n - 1) / 2;
    std::vector<RecordAoS> aos(n);
    RecordsSoA soa;
    soa.price.resize(n);
    soa.size.resize(n);
    soa.venue.resize(n);
    for (int i = 0; i < n; ++i) {
        aos[i] = {1.0, static_cast<std::uint32_t>(i), 0};
        soa.size[i] = static_cast<std::uint32_t>(i);
    }
    assert(sum_field_aos(aos) == expected);
    assert(sum_field_soa(soa) == expected);

    // Reordered record removes padding relative to the wasteful layout.
    assert(tight_sizeof() < sizeof(RecordBad));
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
