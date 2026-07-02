#include <atomic>
#include <chrono>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <new>
#include <string>
#include <thread>
#include <vector>

/*
Exercise - Day 35: Cache-Friendly Data Layout
=============================================

Problem:
    Tune the layout of a per-symbol statistics accumulator.

      1. struct HotStatsBad / HotStatsGood
         Two per-thread counters incremented independently by two threads.
         In the Bad version they share a cache line (false sharing); in the
         Good version each is aligned to its own line with alignas. Provide
         both and a timing harness `race(counters)` to compare.

      2. sum_field_soa vs sum_field_aos
         Given N (price, size, venue) records, sum only the `size` field.
         Implement an AoS scan and an SoA scan; the SoA version should touch
         only contiguous size bytes.

      3. tight_sizeof(): reorder the fields of a record to minimize padding and
         return the improved sizeof so the caller can print Bad vs Good.

Instructions:
    1. Fill in the TODO blocks.
    2. Compile clean. For real numbers build at -O2 and pin threads.
    3. Compare against solution_demo() only after attempting it.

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

// TODO 1: two counters sharing a line (bad) vs padded to own lines (good).
struct HotStatsBad {
    std::atomic<std::uint64_t> a{0};
    std::atomic<std::uint64_t> b{0};
};

struct HotStatsGood {
    alignas(kLine) std::atomic<std::uint64_t> a{0};
    alignas(kLine) std::atomic<std::uint64_t> b{0};
};

template <class Stats>
long long race(Stats& s) {
    constexpr int kIters = 1'000'000;
    auto t0 = std::chrono::steady_clock::now();
    std::thread ta([&] {
        for (int i = 0; i < kIters; ++i) s.a.fetch_add(1, std::memory_order_relaxed);
    });
    std::thread tb([&] {
        for (int i = 0; i < kIters; ++i) s.b.fetch_add(1, std::memory_order_relaxed);
    });
    ta.join();
    tb.join();
    auto t1 = std::chrono::steady_clock::now();
    return std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count();
}

// TODO 2: AoS vs SoA scan over one field.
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

// TODO 3: reordered record to cut padding; return its sizeof.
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


void todo_practice() {
    std::cout << "TODO practice for Day 35: Cache-Friendly Data Layout\n";
    std::cout << "  - Pad the two counters onto separate lines and time the diff.\n";
    std::cout << "  - Scan one field via AoS and via SoA; compare bytes touched.\n";
    std::cout << "  - Reorder a record to minimize padding; print both sizeofs.\n";
}

void solution_demo() {
    using namespace curriculum;
    HotStatsBad bad;
    HotStatsGood good;
    std::cout << "  false-sharing race  = " << race(bad) << " us\n";
    std::cout << "  padded race         = " << race(good)
              << " us (usually faster; machine-dependent)\n";

    constexpr int n = 50'000;
    std::vector<RecordAoS> aos(n);
    RecordsSoA soa;
    soa.price.resize(n);
    soa.size.resize(n);
    soa.venue.resize(n);
    for (int i = 0; i < n; ++i) {
        aos[i] = {1.0, static_cast<std::uint32_t>(i), 0};
        soa.size[i] = static_cast<std::uint32_t>(i);
    }
    std::cout << "  AoS size-sum = " << sum_field_aos(aos)
              << "  SoA size-sum = " << sum_field_soa(soa) << '\n';

    std::cout << "  sizeof(RecordBad) = " << sizeof(RecordBad)
              << "  sizeof(RecordGood) = " << tight_sizeof()
              << " (less padding)\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
