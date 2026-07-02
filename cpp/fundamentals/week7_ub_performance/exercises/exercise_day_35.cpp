#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>
#include <thread>
#include <vector>

/*
Exercise - Day 35: Cache-Friendly Data Layout
=============================================

Problem:
    Tune the layout of a per-symbol statistics accumulator. This exercise is
    about OBSERVABLE layout facts (offsets, sizeof) and correct column sums --
    NOT wall-clock timing.

      1. struct HotStatsBad / HotStatsGood
         Two per-thread counters incremented independently by two threads.
         In the Bad version they share a cache line (false sharing); in the
         Good version each counter is aligned to its OWN cache line with
         alignas(kLine) so the two live on separate lines. `race(counters)`
         drives both threads; whatever the layout, each counter must end at
         exactly kRaceIters.

      2. sum_field_soa vs sum_field_aos
         Given N (price, size, venue) records, sum only the `size` field.
         Implement an AoS scan and an SoA scan; both return the same total.

      3. tight_sizeof(): reorder the fields of RecordGood to minimize padding
         and return its sizeof (should be smaller than sizeof(RecordBad)).

Instructions:
    1. Fill in the TODO blocks.
    2. Compile clean. For real timing numbers build at -O2 and pin threads,
       but the tests here only check correctness and layout, not speed.
    3. See solutions/solution_day_35.cpp only after attempting it.

Quiz:
Q1: Why does false sharing hurt even though each thread writes its OWN counter?
A1: Coherence works at cache-line granularity. If both counters share a 64-byte
    line, each write invalidates the other core's copy of the whole line, so the
    line ping-pongs between cores (RFO traffic) though the data is logically
    independent. Padding each to its own line removes the contention.

Q2: When is AoS actually better than SoA?
A2: When you access most/all fields of a record together (good locality per
    object) or index randomly -- AoS keeps a record's fields on one line. SoA
    wins for column scans over one field across many records.

Q3: What determines a struct's padding?
A3: Each member must sit at an offset that is a multiple of its alignment, and
    sizeof is rounded up to a multiple of the largest member alignment. Ordering
    members large-to-small minimizes the inserted padding bytes.
*/


namespace curriculum {

constexpr std::size_t kLine =
#ifdef __cpp_lib_hardware_interference_size
    std::hardware_destructive_interference_size;
#else
    64;
#endif

constexpr int kRaceIters = 100'000;

// Bad layout: two counters packed adjacently on the same cache line.
struct HotStatsBad {
    std::atomic<std::uint64_t> a{0};
    std::atomic<std::uint64_t> b{0};
};

// TODO 1: pad each counter onto its OWN cache line with alignas(kLine)
// so &b - &a spans at least kLine bytes. (This stub still shares a line.)
struct HotStatsGood {
    std::atomic<std::uint64_t> a{0};  // TODO(you): alignas(kLine)
    std::atomic<std::uint64_t> b{0};  // TODO(you): alignas(kLine)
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

// AoS vs SoA scan over one field.
struct RecordAoS {
    double price;
    std::uint32_t size;
    std::uint32_t venue;
};

// TODO 2a: sum only the `size` field across an AoS vector.
std::uint64_t sum_field_aos(const std::vector<RecordAoS>& /*v*/) {
    // TODO(you): accumulate r.size for each record.
    return 0;
}

struct RecordsSoA {
    std::vector<double> price;
    std::vector<std::uint32_t> size;
    std::vector<std::uint32_t> venue;
};

// TODO 2b: sum the contiguous `size` column of an SoA layout.
std::uint64_t sum_field_soa(const RecordsSoA& /*v*/) {
    // TODO(you): accumulate over v.size (the dense column).
    return 0;
}

// Fields deliberately ordered to waste padding.
struct RecordBad {  // char, double, char -> padding around the double
    char flag;
    double px;
    char venue;
};

// TODO 3: reorder these fields (largest first) to minimize padding.
struct RecordGood {  // TODO(you): reorder to pack tightly
    char flag;
    double px;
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
