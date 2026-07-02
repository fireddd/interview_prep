#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdio>
#include <limits>
#include <thread>
#include <vector>

/*
Exercise -- Day 41: The CAS retry loop (lock-free fetch_max)
===========================================================

There is no hardware fetch_max on most CPUs, so you build one with a
compare-exchange retry loop: read a snapshot, compute the new value, CAS it in,
retry if someone changed the target under you. Fill in atomic_fetch_max() so the
asserts in tests() pass. Study content/day_41_lock_free_theory.cpp first.

Rules to get right:
  - atomic_fetch_max must NEVER lower target: only CAS when value > current.
  - On a failed CAS, compare_exchange reloads `cur` with the live value; loop and
    re-test `value > cur`, because another thread may already have raised it past
    `value` (in which case you stop without writing).
  - Use acq_rel on success so the winning write is published and each reader that
    observes it also observes prior writes; relaxed on the failure reload.

parallel_max() is provided; it is built entirely on atomic_fetch_max, so it only
works once your loop is correct.

Quiz:
Q1: Why is this only lock-free and not wait-free?
A1: some thread always wins each CAS round (system progress), but one unlucky
    thread can keep losing its CAS under load and retry unboundedly -- it is not
    guaranteed to finish in a bounded number of its own steps.
Q2: Why re-test `value > cur` after a failed CAS instead of just retrying?
A2: a competing thread may have raised target above `value`; writing then would
    LOWER the max. Re-testing lets us bail out and preserve the monotonic max.
Q3: Why is the final maximum independent of thread interleaving?
A3: max is commutative and associative, and the loop never lowers target, so any
    order of updates converges to the same global maximum -- a deterministic test.
*/

namespace curriculum {

// Raise target to max(target, value) without ever lowering it. Lock-free.
void atomic_fetch_max(std::atomic<long long>& target, long long value) {
    // TODO(you): load target (relaxed) into cur; while value > cur and the CAS
    // (cur -> value, acq_rel on success, relaxed on failure) fails, loop. When
    // value <= cur, stop without writing.
    (void)target;
    (void)value;
}

// Built on atomic_fetch_max: split v across n_threads, each raising a shared hi.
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
