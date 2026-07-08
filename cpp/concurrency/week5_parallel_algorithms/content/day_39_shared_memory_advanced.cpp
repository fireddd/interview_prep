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
Day 39: False Sharing and Cache Lines
=====================================

CPUs do not move memory one byte at a time. They move it in fixed-size blocks
called *cache lines* -- 64 bytes on x86-64, 128 bytes on Apple Silicon. When a
core reads any byte, the whole line is pulled into that core's private L1/L2
cache. When a core WRITES, the cache-coherence protocol (MESI) must give that
core exclusive ownership of the line and invalidate every other core's copy.

*False sharing* is the performance bug that falls out of this: two threads write
to two DIFFERENT variables that happen to sit in the SAME cache line. Logically
there is no conflict -- they never touch the same variable -- but the hardware
tracks ownership per line, not per variable. So every write by thread A yanks the
line away from thread B and vice-versa. The line ping-pongs between cores over
the interconnect, and each "independent" increment now pays a cross-core cache
miss. Nothing is incorrect -- the counts are exactly right -- but throughput can
collapse by 10x. It is the classic "100% CPU, near-zero progress" symptom.

The fix does not change the algorithm at all: put each hot variable on its OWN
cache line so no two threads ever share one. You do that with `alignas(N)` where
N is the line size. The portable name for that size is
`std::hardware_destructive_interference_size` (in <new>) -- "the minimum spacing
that avoids destructive interference." Honesty note: on this libc++ toolchain
that constant reports 64, but the physical line here is 128 bytes, so padding to
64 removes almost all of the penalty while padding to the true 128 squeezes out
the last bit. We use the standard constant and call out the gap.

We demonstrate with the exact thing interviewers ask about: a per-thread counter
array. Packed (8-byte atomics side by side), four threads share one or two lines
and the array thrashes. Padded (each counter alignas'd to a line), the thrash is
gone. Same increments, same final counts -- only the wall-clock time differs, and
we print both so the speedup is visible, not asserted-away.

(Related tool, mentioned for the interview: `std::atomic_ref<T>` lets you apply
atomic operations to a plain, non-atomic object -- e.g. one element of an
ordinary array shared across a pool -- without making the whole array atomic.
The false-sharing rules are identical: pad the elements you hammer.)

What you will be able to do after this lesson:
    - Define a cache line and explain the MESI ping-pong behind false sharing.
    - Reproduce false sharing on a per-thread counter array and measure it.
    - Fix it with alignas + std::hardware_destructive_interference_size WITHOUT
      touching the algorithm.
    - Explain why the counts are still correct even in the slow version.

Interview checkpoints:
    - "What is false sharing? Detect and fix it in a per-thread counter array."
    - "Two threads increment adjacent fields; throughput drops 10x. Explain, then
      fix with alignas and hardware_destructive_interference_size."
    - "Explain the L1/L2/L3 hierarchy and how line size drives per-worker layout."
*/

namespace curriculum {

using Clock = std::chrono::steady_clock;
static double ms_since(Clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

// The portable cache-line size. On this libc++ it is 64; the physical line on
// Apple Silicon is 128, so 64 removes most (not quite all) false sharing. On x86
// 64 is exact. If the constant is missing on some toolchain, fall back to 64.
#ifdef __cpp_lib_hardware_interference_size
constexpr std::size_t kCacheLine = std::hardware_destructive_interference_size;
#else
constexpr std::size_t kCacheLine = 64;
#endif

constexpr int kThreads = 4;
constexpr long kIters = 8'000'000;   // per-thread increments

// PACKED: four 8-byte atomics laid out back-to-back -> they land in the same
// one or two cache lines. Adjacent threads' writes fight over those lines.
struct PackedCounters {
    std::atomic<long> c[kThreads];
    PackedCounters() { for (auto& a : c) a.store(0); }
};

// PADDED: each counter is aligned to a full cache line, so no two counters ever
// share a line. Same type, same operations -- just spaced out in memory.
struct alignas(kCacheLine) PaddedCounter {
    std::atomic<long> v{0};
};

template <class GetCounter>
double hammer(GetCounter get, long& out_total) {
    auto t0 = Clock::now();
    std::vector<std::thread> threads;
    for (int t = 0; t < kThreads; ++t) {
        threads.emplace_back([t, get] {
            std::atomic<long>& mine = get(t);   // each thread owns one counter
            for (long i = 0; i < kIters; ++i)
                mine.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& th : threads) th.join();
    long total = 0;
    for (int t = 0; t < kThreads; ++t) total += get(t).load();
    out_total = total;
    return ms_since(t0);
}

void demo_false_sharing() {
    std::cout << "Demo: " << kThreads << " threads, each incrementing its OWN "
              << "counter " << kIters << " times\n";
    std::cout << "  (cache line size in use: " << kCacheLine << " bytes)\n";

    // --- Slow: packed counters share cache lines (false sharing). ---
    PackedCounters packed;
    long total_packed = 0;
    double t_packed = hammer([&](int t) -> std::atomic<long>& { return packed.c[t]; },
                             total_packed);

    // --- Fast: each counter on its own cache line (no false sharing). ---
    std::vector<PaddedCounter> padded(kThreads);
    long total_padded = 0;
    double t_padded = hammer([&](int t) -> std::atomic<long>& { return padded[t].v; },
                             total_padded);

    const long expected = static_cast<long>(kThreads) * kIters;
    std::cout << "  correctness: packed total=" << total_packed
              << " padded total=" << total_padded
              << " (both expected " << expected << ") -> "
              << (total_packed == expected && total_padded == expected
                      ? "both CORRECT\n" : "WRONG\n");
    std::printf("  packed (shared lines) : %8.1f ms\n", t_packed);
    std::printf("  padded (own lines)    : %8.1f ms  -> %.1fx faster\n",
                t_padded, t_packed / t_padded);
    std::cout << "  Same algorithm, same result. The only change was memory\n"
              << "  layout: giving each counter its own cache line stops the\n"
              << "  line from ping-ponging between cores.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 39: False Sharing and Cache Lines\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_false_sharing();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. CPUs cache memory in fixed-size lines (64B x86, 128B Apple Silicon)\n"
        "     and track ownership PER LINE, not per variable.\n"
        "  2. False sharing = two threads writing different variables in the same\n"
        "     line. The line ping-pongs between cores; throughput can drop ~10x.\n"
        "  3. Results stay CORRECT -- it is purely a performance bug. Symptom:\n"
        "     100% CPU, near-zero throughput.\n"
        "  4. Fix without touching the algorithm: alignas(cache line) each hot\n"
        "     datum so no two threads share a line -- use\n"
        "     std::hardware_destructive_interference_size for the size.\n"
        "  5. That constant can under-report (64 here vs a 128B physical line);\n"
        "     pad to the true line size to remove the last of the penalty.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference std::hardware_destructive_interference_size — the standard
//   constant for padding hot data apart to avoid false sharing —
//   https://en.cppreference.com/w/cpp/thread/hardware_destructive_interference_size
// - Herb Sutter — "Eliminate False Sharing" — a clear walkthrough of the
//   cache-line ping-pong and how padding fixes it —
//   https://herbsutter.com/2009/05/15/effective-concurrency-eliminate-false-sharing/
// - Wikipedia: False sharing — the one-paragraph mental model plus the MESI
//   coherence background —
//   https://en.wikipedia.org/wiki/False_sharing
// =============================================================================
