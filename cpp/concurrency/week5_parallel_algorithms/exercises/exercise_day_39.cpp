#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <new>
#include <thread>
#include <vector>

/*
Exercise - Day 39: False Sharing and Cache Lines
================================================

Problem: implement the padding that eliminates false sharing, plus a small
parallel reduction that must stay correct.

    1. PaddedCounter
         A struct wrapping one std::atomic<long> v{0}, aligned so that each
         instance occupies its OWN cache line (use alignas with the cache-line
         size). The assert checks sizeof(PaddedCounter) >= the line size, i.e.
         two adjacent PaddedCounters cannot share a line.

    2. parallel_sum_per_thread(values, num_threads)
         Sum `values` using num_threads workers. Give each worker a PRIVATE
         local accumulator (a plain long on its own stack), split the range
         across workers, and add the locals together at the end. Do NOT have all
         workers hammer one shared atomic. Return the total; it must equal the
         serial sum.

Fill in every TODO(you). tests() fails (assert) until correct.

Quiz:
Q1: What is false sharing, and why does it hurt even though the threads touch
    different variables?
A1: Two threads write different variables that live in the same cache line. The
    hardware tracks ownership per line, so each write invalidates the other
    core's copy; the line ping-pongs between cores, adding a cache miss per
    write. Throughput drops though nothing is logically shared.

Q2: How do you fix it without changing the algorithm?
A2: Pad/align each hot variable onto its own cache line with alignas(N), where N
    is std::hardware_destructive_interference_size (the line size). No algorithm
    change -- only memory layout.

Q3: In the slow (false-sharing) version, are the results wrong?
A3: No. False sharing is purely a performance problem; the computed values are
    correct. Symptom is 100% CPU with near-zero throughput.

Q4: When would you use std::atomic_ref instead of std::atomic?
A4: When you need atomic operations on an object that is normally plain/non-
    atomic -- e.g. one element of an ordinary array shared across a pool -- you
    wrap it in std::atomic_ref for the duration instead of making the whole
    array std::atomic. (Same false-sharing rules apply: pad hot elements.)
*/

namespace curriculum {

#ifdef __cpp_lib_hardware_interference_size
constexpr std::size_t kCacheLine = std::hardware_destructive_interference_size;
#else
constexpr std::size_t kCacheLine = 64;
#endif

// TODO(you): add the alignas so each PaddedCounter sits on its own cache line.
struct /* alignas(...) */ PaddedCounter {
    std::atomic<long> v{0};
};

// TODO(you): sum values[] with num_threads workers, each using a PRIVATE local
// accumulator, then merge the locals. No shared atomic on the hot path.
long parallel_sum_per_thread(const std::vector<long>& values, int num_threads) {
    (void)values; (void)num_threads;
    return -1;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1. Padding: adjacent PaddedCounters must not share a cache line.
    // (Runtime asserts, not static_assert, so the stub still COMPILES and the
    // failure shows up when you run it.)
    assert(sizeof(PaddedCounter) >= kCacheLine);
    assert(alignof(PaddedCounter) >= kCacheLine);
    // Two of them are at least a line apart in an array.
    PaddedCounter arr[2];
    auto a0 = reinterpret_cast<std::uintptr_t>(&arr[0]);
    auto a1 = reinterpret_cast<std::uintptr_t>(&arr[1]);
    assert(a1 - a0 >= kCacheLine);

    // 2. Parallel reduction stays correct.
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
