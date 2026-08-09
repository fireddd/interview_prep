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
Day 35: Cache-Friendly Data Layout
==================================

At HFT latencies the memory system, not the ALU, is the bottleneck. A modern
core executes an add in well under a nanosecond, but an L1 hit is ~1ns, an L3
hit tens of ns, and a main-memory miss ~100ns -- a hundred instructions of
stall. The hardware moves data in fixed 64-byte cache lines, so *how you lay
out your bytes* determines how many of those misses you pay. Three levers
dominate: (1) spatial locality -- pack data you touch together into the same
lines; (2) avoid false sharing -- keep independently-written data on separate
lines so cores don't ping-pong ownership; and (3) choose AoS vs SoA to match
your access pattern so every fetched line is fully used.

This is "mechanical sympathy": designing with the cache in mind. In a market-
data handler, storing prices in a flat contiguous array (SoA) that you scan
linearly lets the hardware prefetcher stream lines ahead of you, turning misses
into hits. Padding a per-thread counter to its own line removes coherence
traffic that can cost a 10x throughput drop. These are algorithm-preserving
changes -- same math, radically different latency.

Topics Covered:
    1. the latency hierarchy and the 64-byte cache line as the unit of transfer
    2. spatial vs temporal locality; the hardware prefetcher rewards linearity
    3. false sharing: two cores writing one line -> coherence ping-pong
    4. alignas to pad it away -- and why production hardcodes 64 with a
       static_assert instead of using hardware_destructive_interference_size
    5. AoS vs SoA: match layout to access pattern; kill wasted line bytes
    6. struct field ordering and padding to shrink hot objects
    7. __builtin_prefetch and why software prefetch is a last resort
    8. HFT angle: SoA hot arrays, per-thread cache-line isolation, tight structs

Expert checkpoints:
    - Estimate cache misses for a given loop and layout from line size.
    - Diagnose false sharing from perf counters and fix it with alignas without
      touching the algorithm.
    - Choose AoS vs SoA for a workload and justify it by bytes-touched-per-line.
    - Reorder struct fields to minimize padding and state the new sizeof.
*/


namespace curriculum {

// WHY THIS IS A HARDCODED 64 AND NOT THE STANDARD CONSTANT.
//
// std::hardware_destructive_interference_size looks like the principled choice,
// and in a single-TU exercise it is. In production it is an ABI hazard, and
// knowing why is a sharper answer than reciting the constant's name:
//
//   1. IT IS IMPLEMENTATION-DEFINED. The standard requires only that it be at
//      least alignof(max_align_t). libstdc++ and libc++ are separate
//      implementations and are under no obligation to agree, and neither is
//      obliged to match the line size of the chip you actually run on.
//   2. IT LEAKS INTO YOUR LAYOUT. alignas(kLine) changes sizeof and alignof of
//      the containing type. If a header is compiled into two translation units
//      whose toolchains disagree about the value -- different compiler,
//      different version, different target -- the two TUs disagree about the
//      layout of the same type. That is an ODR violation, and it does not
//      produce a diagnostic; it produces corruption. GCC considers this serious
//      enough to warn about it by default (-Winterference-size) whenever you
//      use the constant in an ABI-sensitive position.
//   3. IT MAY NOT MATCH YOUR HARDWARE ANYWAY. Apple Silicon P-cores use 128-byte
//      cache lines while the E-cores use 64; x86-64 servers use 64 but stream
//      pairs of lines under the adjacent-line prefetcher, so 128 is sometimes
//      the padding that actually stops the ping-pong. No single constant is
//      right for every core in the machine, let alone every machine.
//
// So the production idiom is: pick the number yourself, name it, and
// static_assert that the standard constant has not drifted away from it. You get
// a stable ABI, and you get a compile error the day the assumption stops
// holding, instead of a silent layout change.
inline constexpr std::size_t kLine = 64;  // x86-64 and ARM64 line size

#ifdef __cpp_lib_hardware_interference_size
// If the toolchain offers the constant, use it as a CHECK, not as the value.
// (Deliberately >=: padding to more than a line is safe, padding to less is not.)
static_assert(kLine >= std::hardware_destructive_interference_size ||
                  std::hardware_destructive_interference_size % kLine == 0,
              "kLine disagrees with this toolchain's destructive interference "
              "size -- re-check the target's cache line size before shipping");
#endif

// --- False sharing: two counters that share a cache line -------------------
// Both threads only write their own counter, yet if the counters sit in the
// same 64-byte line every write invalidates the other core's copy -> the line
// ping-pongs. Padding each to its own line removes the coherence traffic.
struct SharedCounters {
    std::atomic<std::uint64_t> a{0};
    std::atomic<std::uint64_t> b{0};  // likely same line as `a` -> false sharing
};

struct PaddedCounters {
    alignas(kLine) std::atomic<std::uint64_t> a{0};
    alignas(kLine) std::atomic<std::uint64_t> b{0};  // forced onto its own line
};

template <class Counters>
long long time_two_writers(Counters& c) {
    constexpr int kIters = 2'000'000;
    auto start = std::chrono::steady_clock::now();
    std::thread t1([&] {
        for (int i = 0; i < kIters; ++i) c.a.fetch_add(1, std::memory_order_relaxed);
    });
    std::thread t2([&] {
        for (int i = 0; i < kIters; ++i) c.b.fetch_add(1, std::memory_order_relaxed);
    });
    t1.join();
    t2.join();
    auto end = std::chrono::steady_clock::now();
    return std::chrono::duration_cast<std::chrono::microseconds>(end - start).count();
}

void demo_false_sharing() {
    std::cout << "Demo: false sharing -- same line vs padded to separate lines\n";
    SharedCounters shared;
    PaddedCounters padded;
    long long us_shared = time_two_writers(shared);
    long long us_padded = time_two_writers(padded);
    std::cout << "  cache line size = " << kLine << " bytes\n";
    std::cout << "  shared (false sharing) = " << us_shared << " us\n";
    std::cout << "  padded (alignas line)  = " << us_padded << " us"
              << " (usually much faster; timings are machine-dependent)\n";
}

// --- AoS vs SoA: match layout to the access pattern ------------------------
// Array-of-Structs interleaves fields; a scan that touches only `price` still
// drags `qty` and `flags` into cache -> wasted line bytes. Struct-of-Arrays
// stores each field contiguously, so a price scan uses 100% of every line and
// the prefetcher streams perfectly.
struct QuoteAoS {
    double price;
    std::uint32_t qty;
    std::uint32_t flags;
};

double sum_prices_aos(const std::vector<QuoteAoS>& v) {
    double s = 0;
    for (const auto& q : v) s += q.price;  // strided: skips qty+flags each step
    return s;
}

struct QuotesSoA {
    std::vector<double> price;
    std::vector<std::uint32_t> qty;
    std::vector<std::uint32_t> flags;
};

double sum_prices_soa(const QuotesSoA& v) {
    double s = 0;
    for (double p : v.price) s += p;  // dense contiguous scan: full line use
    return s;
}

void demo_aos_vs_soa() {
    std::cout << "Demo: AoS vs SoA for a price-only scan\n";
    constexpr int n = 100'000;
    std::vector<QuoteAoS> aos(n);
    QuotesSoA soa;
    soa.price.resize(n);
    soa.qty.resize(n);
    soa.flags.resize(n);
    for (int i = 0; i < n; ++i) {
        aos[i] = {static_cast<double>(i), 1, 0};
        soa.price[i] = static_cast<double>(i);
    }
    auto t0 = std::chrono::steady_clock::now();
    double sa = sum_prices_aos(aos);
    auto t1 = std::chrono::steady_clock::now();
    double ss = sum_prices_soa(soa);
    auto t2 = std::chrono::steady_clock::now();
    std::cout << "  AoS sum=" << sa << " time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t1 - t0).count()
              << " us (drags qty+flags into cache)\n";
    std::cout << "  SoA sum=" << ss << " time="
              << std::chrono::duration_cast<std::chrono::microseconds>(t2 - t1).count()
              << " us (dense; prefetcher-friendly)\n";
}

// --- Struct field ordering: kill padding, shrink the hot object ------------
// The compiler inserts padding to satisfy each member's alignment. Ordering
// members large-to-small minimizes padding, so more objects fit per line.
struct BadlyOrdered {  // char, double, char -> padding sandwiches the double
    char a;
    double b;
    char c;
};

struct WellOrdered {   // double first, then the two chars pack together
    double b;
    char a;
    char c;
};

void demo_struct_packing() {
    std::cout << "Demo: field ordering changes sizeof via padding\n";
    std::cout << "  sizeof(BadlyOrdered) = " << sizeof(BadlyOrdered)
              << "  sizeof(WellOrdered) = " << sizeof(WellOrdered)
              << " (fewer padding bytes -> more objects per line)\n";
}

// --- Software prefetch: a last-resort latency hider ------------------------
// If you must chase a data-dependent stride the hardware prefetcher can't see,
// __builtin_prefetch pulls a line toward the cache ahead of use. Measure: it
// helps only when you have enough independent work to cover the latency.
std::uint64_t sum_with_prefetch(const std::vector<std::uint64_t>& v,
                                std::size_t distance) {
    std::uint64_t acc = 0;
    for (std::size_t i = 0; i < v.size(); ++i) {
        if (i + distance < v.size())
            __builtin_prefetch(&v[i + distance], 0 /*read*/, 3 /*high locality*/);
        acc += v[i];
    }
    return acc;
}

void demo_prefetch() {
    std::cout << "Demo: software prefetch hint (measure before trusting it)\n";
    std::vector<std::uint64_t> v(50'000);
    for (std::size_t i = 0; i < v.size(); ++i) v[i] = i;
    std::cout << "  prefetched sum = " << sum_with_prefetch(v, 16)
              << " (hint issued 16 elements ahead)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 35: Cache-Friendly Data Layout\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_false_sharing();
    curriculum::demo_aos_vs_soa();
    curriculum::demo_struct_packing();
    curriculum::demo_prefetch();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  1. Data moves in 64-byte lines; misses cost ~100ns -- layout,\n";
    std::cout << "     not arithmetic, sets hot-path latency.\n";
    std::cout << "  2. False sharing: independent writes to one line ping-pong it;\n";
    std::cout << "     alignas(kLine) fixes it -- and kLine is a hardcoded 64\n"
                 "     with a static_assert, NOT hardware_destructive_interference_size,\n"
                 "     because that constant is implementation-defined and leaks\n"
                 "     into your ABI (GCC warns: -Winterference-size).\n";
    std::cout << "  3. SoA beats AoS when you scan one field; every line is fully\n";
    std::cout << "     used and the prefetcher streams ahead.\n";
    std::cout << "  4. Order struct fields large-to-small to cut padding.\n";
    std::cout << "  5. __builtin_prefetch is a last resort -- measure; it helps only\n";
    std::cout << "     with independent work to hide the latency.\n";
    std::cout << "  6. HFT: SoA hot arrays + per-thread line isolation + tight PODs.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::hardware_destructive_interference_size: the portable
//   cache-line-size constant to alignas away false sharing.
//   https://en.cppreference.com/w/cpp/thread/hardware_destructive_interference_size
// - C++ Core Guidelines Per.19 — access memory predictably so the hardware
//   prefetcher can stream lines ahead of you (linear layout wins).
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#rper-access
// - Agner Fog — "Optimizing software in C++" (PDF): cache, alignment, and
//   data-layout guidance from the definitive optimization manuals.
//   https://www.agner.org/optimize/optimizing_cpp.pdf
// - Chandler Carruth, CppCon 2014 — "Efficiency with Algorithms, Performance
//   with Data Structures": why contiguous layout beats pointer-chasing.
//   https://www.youtube.com/watch?v=fHNmRkzxHWs
// =============================================================================
