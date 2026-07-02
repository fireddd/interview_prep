#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

/*
Solution - Day 1: Concurrency Fundamentals
==========================================
Complete reference for exercise_day_01.cpp. Standalone: compiles, runs, and
prints "All tests passed."
*/


namespace curriculum {

// Atomic fetch_add makes each increment indivisible, so nothing is lost.
long long race_free_total(int n_threads, int per_thread) {
    std::atomic<long long> counter{0};
    std::vector<std::thread> ts;
    ts.reserve(n_threads);
    for (int t = 0; t < n_threads; ++t) {
        ts.emplace_back([&counter, per_thread] {
            for (int i = 0; i < per_thread; ++i)
                counter.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& th : ts) th.join();
    return counter.load();
}

// Disjoint chunks -> no shared writes -> no synchronization on the data. Each
// thread writes its own partials_ slot; we join, then sum the partials.
long long parallel_sum(const std::vector<long long>& values, int n_threads) {
    const std::size_t n = values.size();
    if (n_threads < 1) n_threads = 1;
    if (static_cast<std::size_t>(n_threads) > n && n > 0)
        n_threads = static_cast<int>(n);
    if (n == 0) return 0;

    std::vector<long long> partials(n_threads, 0);
    std::vector<std::thread> ts;
    ts.reserve(n_threads);
    const std::size_t chunk = (n + n_threads - 1) / n_threads;  // ceil-div
    for (int t = 0; t < n_threads; ++t) {
        const std::size_t begin = std::min(n, static_cast<std::size_t>(t) * chunk);
        const std::size_t end   = std::min(n, begin + chunk);
        ts.emplace_back([&values, &partials, t, begin, end] {
            long long s = 0;
            for (std::size_t i = begin; i < end; ++i) s += values[i];
            partials[t] = s;   // this thread's own slot -> no race
        });
    }
    for (auto& th : ts) th.join();
    long long total = 0;
    for (long long p : partials) total += p;
    return total;
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;
    assert(race_free_total(4, 10000) == 40000);
    assert(race_free_total(8, 50000) == 400000);
    assert(race_free_total(1, 0) == 0);

    std::vector<long long> v;
    long long expected = 0;
    for (int i = 1; i <= 10000; ++i) { v.push_back(i); expected += i; }
    assert(parallel_sum(v, 4) == expected);
    assert(parallel_sum(v, 7) == expected);
    assert(parallel_sum({}, 4) == 0);
}

int main() {
    tests();
    std::printf("race_free_total(4, 10000) = %lld (expected 40000)\n",
                curriculum::race_free_total(4, 10000));
    std::vector<long long> v;
    for (int i = 1; i <= 100; ++i) v.push_back(i);
    std::printf("parallel_sum(1..100, 4)   = %lld (expected 5050)\n",
                curriculum::parallel_sum(v, 4));
    std::puts("All tests passed.");
    return 0;
}
