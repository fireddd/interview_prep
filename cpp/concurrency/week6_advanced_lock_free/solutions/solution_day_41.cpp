#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <limits>
#include <thread>
#include <vector>

/*
Reference solution -- Day 41: the CAS retry loop (lock-free fetch_max).
atomic_fetch_max: load a snapshot, and while value strictly exceeds it, CAS the
target up to value; the failed CAS reloads the snapshot so we re-test and never
lower the target. Lock-free (system always advances) but not wait-free (a thread
can lose repeatedly). parallel_max shards the input and folds via atomic_fetch_max;
the result is order-independent because max is commutative/associative.
*/

namespace curriculum {

void atomic_fetch_max(std::atomic<long long>& target, long long value) {
    long long cur = target.load(std::memory_order_relaxed);
    while (value > cur &&
           !target.compare_exchange_weak(cur, value,
               std::memory_order_acq_rel, std::memory_order_relaxed)) {
        // cur was reloaded with the live value; loop re-tests value > cur.
    }
}

long long parallel_max(const std::vector<long long>& v, int n_threads) {
    std::atomic<long long> hi{std::numeric_limits<long long>::min()};
    if (v.empty()) return hi.load();
    if (n_threads < 1) n_threads = 1;
    n_threads = std::min<int>(n_threads, static_cast<int>(v.size()));
    const std::size_t chunk = (v.size() + n_threads - 1) / n_threads;
    std::vector<std::thread> ts;
    for (int t = 0; t < n_threads; ++t) {
        const std::size_t begin = static_cast<std::size_t>(t) * chunk;
        const std::size_t end = std::min(begin + chunk, v.size());
        if (begin >= end) break;
        ts.emplace_back([&hi, &v, begin, end] {
            for (std::size_t i = begin; i < end; ++i) atomic_fetch_max(hi, v[i]);
        });
    }
    for (auto& th : ts) th.join();
    return hi.load();
}

}  // namespace curriculum

static void tests() {
    using curriculum::atomic_fetch_max;
    using curriculum::parallel_max;

    // 1) single-threaded: never lowers, raises correctly
    std::atomic<long long> m{5};
    atomic_fetch_max(m, 3);
    assert(m.load() == 5);
    atomic_fetch_max(m, 10);
    assert(m.load() == 10);
    atomic_fetch_max(m, 10);
    assert(m.load() == 10);

    // 2) negatives from a min-initialized target
    std::atomic<long long> n{std::numeric_limits<long long>::min()};
    atomic_fetch_max(n, -100);
    assert(n.load() == -100);
    atomic_fetch_max(n, -5);
    assert(n.load() == -5);
    atomic_fetch_max(n, -50);
    assert(n.load() == -5);

    // 3) concurrent: many threads raise one target; final == global max
    std::atomic<long long> hi{std::numeric_limits<long long>::min()};
    constexpr int kThreads = 8, kPer = 10000;
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t)
        ts.emplace_back([&hi, t] {
            for (int i = 0; i < kPer; ++i)
                atomic_fetch_max(hi, static_cast<long long>(t) * kPer + i);
        });
    for (auto& th : ts) th.join();
    assert(hi.load() == static_cast<long long>(kThreads) * kPer - 1);

    // 4) parallel_max over a vector -- deterministic vs ground truth
    std::vector<long long> data;
    for (int i = 0; i < 1000; ++i) data.push_back((static_cast<long long>(i) * 7919) % 1000003);
    const long long truth = *std::max_element(data.begin(), data.end());
    assert(parallel_max(data, 4) == truth);
    assert(parallel_max(data, 1) == truth);
    assert(parallel_max(data, 64) == truth);
    assert(parallel_max({42}, 4) == 42);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
