#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <random>
#include <thread>
#include <vector>

/*
Solution - Day 29: Testing and Debugging Concurrent Code
========================================================
Full working reference for exercise_day_29.cpp. tests() is identical to the
exercise; the stubs are implemented correctly here.
*/

namespace curriculum {

class ThreadSafeCounter {
public:
    ThreadSafeCounter() = default;

    // fetch_add is a single atomic read-modify-write: no update can be lost. The
    // default seq_cst ordering is fine; relaxed would also give a correct total
    // for a standalone counter, but we keep the default for clarity.
    void add(long long n) { value_.fetch_add(n); }

    void increment() { value_.fetch_add(1); }

    long long get() const { return value_.load(); }

private:
    std::atomic<long long> value_{0};
};

inline long long stress_sum_with_fixed_seed(int iterations, int threads,
                                            uint32_t seed) {
    // Reproducible workload from the fixed seed.
    std::mt19937 rng(seed);
    std::uniform_int_distribution<int> dist(1, 20);
    std::vector<std::vector<int>> work(threads, std::vector<int>(50));
    long long expected_total = 0;
    for (auto& row : work)
        for (int& v : row) { v = dist(rng); expected_total += v; }

    for (int iter = 0; iter < iterations; ++iter) {
        ThreadSafeCounter counter;
        std::vector<std::thread> ts;
        for (int t = 0; t < threads; ++t) {
            ts.emplace_back([&, t] {
                long long local = 0;
                for (int v : work[t]) local += v;
                counter.add(local);
            });
        }
        for (auto& th : ts) th.join();
        assert(counter.get() == expected_total);  // invariant, every iteration
    }
    return expected_total;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    {
        ThreadSafeCounter c;
        constexpr int kThreads = 8;
        constexpr int kPer = 10000;
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kPer; ++i) c.increment();
            });
        for (auto& t : ts) t.join();
        assert(c.get() == static_cast<long long>(kThreads) * kPer);
    }

    {
        ThreadSafeCounter c;
        c.add(5);
        c.add(-2);
        c.increment();
        assert(c.get() == 4);
    }

    {
        long long expected = stress_sum_with_fixed_seed(500, 4, 987654321u);
        assert(expected > 0);
        long long again = stress_sum_with_fixed_seed(1, 4, 987654321u);
        assert(again == expected);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
