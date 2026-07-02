#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <new>
#include <thread>
#include <vector>

/*
Solution - Day 39: False Sharing and Cache Lines
================================================
Reference implementation for exercise_day_39.cpp. Standalone; compiles, runs,
prints "All tests passed."
*/

namespace curriculum {

#ifdef __cpp_lib_hardware_interference_size
constexpr std::size_t kCacheLine = std::hardware_destructive_interference_size;
#else
constexpr std::size_t kCacheLine = 64;
#endif

// alignas(kCacheLine) forces each instance onto its own cache line, so two
// adjacent counters can never share a line -> no false sharing.
struct alignas(kCacheLine) PaddedCounter {
    std::atomic<long> v{0};
};

long parallel_sum_per_thread(const std::vector<long>& values, int num_threads) {
    if (num_threads < 1) num_threads = 1;
    const std::size_t n = values.size();
    std::vector<long> locals(static_cast<std::size_t>(num_threads), 0);
    std::vector<std::thread> threads;
    const std::size_t span = (n + num_threads - 1) / num_threads;   // ceil
    for (int t = 0; t < num_threads; ++t) {
        std::size_t lo = static_cast<std::size_t>(t) * span;
        std::size_t hi = std::min(lo + span, n);
        threads.emplace_back([&values, &locals, t, lo, hi] {
            long local = 0;                       // private accumulator
            for (std::size_t i = lo; i < hi; ++i) local += values[i];
            locals[static_cast<std::size_t>(t)] = local;   // one write, at the end
        });
    }
    for (auto& th : threads) th.join();
    long total = 0;
    for (long x : locals) total += x;
    return total;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    assert(sizeof(PaddedCounter) >= kCacheLine);
    assert(alignof(PaddedCounter) >= kCacheLine);
    PaddedCounter arr[2];
    auto a0 = reinterpret_cast<std::uintptr_t>(&arr[0]);
    auto a1 = reinterpret_cast<std::uintptr_t>(&arr[1]);
    assert(a1 - a0 >= kCacheLine);

    std::vector<long> values(100000);
    long expected = 0;
    for (std::size_t i = 0; i < values.size(); ++i) {
        values[i] = static_cast<long>(i % 7);
        expected += values[i];
    }
    assert(parallel_sum_per_thread(values, 4) == expected);
    assert(parallel_sum_per_thread(values, 1) == expected);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
