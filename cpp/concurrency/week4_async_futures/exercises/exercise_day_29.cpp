#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstdio>
#include <mutex>
#include <random>
#include <thread>
#include <vector>

/*
Exercise - Day 29: Testing and Debugging Concurrent Code
========================================================

Problem:
    Implement TWO things (both marked TODO(you)):

      1. ThreadSafeCounter -- a counter that N threads can increment concurrently
         with NO lost updates. Use std::atomic<long long> (or a std::mutex). It
         needs add(n), increment(), and get().

      2. stress_sum_with_fixed_seed(iterations, threads, seed) -- a stress-test
         harness. From the fixed seed, build a reproducible per-thread workload
         (random ints). Then run the concurrent summation `iterations` times; on
         each run, N threads add their chunk into a ThreadSafeCounter, and you
         ASSERT the counter equals the known expected total. Return that expected
         total so the caller can double-check it.

    Because the seed is fixed, the workload -- and therefore the expected total --
    is identical on every run. The only thing varying across iterations is the
    thread interleaving, which is exactly what a stress test probes.

    The asserts below FAIL until ThreadSafeCounter is correct. Do not open
    solutions/solution_day_29.cpp until you have tried.

Quiz:
Q1: What is the precise definition of a data race in C++?
A1: Two accesses to the same memory location from different threads, not ordered
    by any synchronization, where at least one access is a write. It is
    undefined behavior.

Q2: What does ThreadSanitizer actually detect, and how?
A2: It instruments memory accesses at runtime and maintains the happens-before
    relation. It reports a race when two conflicting accesses (one a write) have
    no happens-before edge between them -- even if that run did not corrupt data.

Q3: Why can't you test a concurrent bug by trying every interleaving?
A3: For n threads of k steps there are (n*k)!/(k!)^n interleavings -- astronomically
    many even for tiny n,k. You stress-test to sample many, and sanitize.

Q4: Why pin the RNG seed (std::mt19937 with a constant) in the harness?
A4: It makes the workload and the expected result deterministic and reproducible,
    so a failure can be reproduced and debugged. It removes data nondeterminism,
    leaving only the interleaving under test.
*/

namespace curriculum {

class ThreadSafeCounter {
public:
    ThreadSafeCounter() = default;

    void add(long long n) {
        // TODO(you): atomically add n to the counter (fetch_add or mutex).
        (void)n;
    }

    void increment() {
        // TODO(you): atomically add 1.
    }

    long long get() const {
        // TODO(you): return the current value.
        return -1;  // wrong sentinel until implemented
    }

private:
    // TODO(you): pick a representation that supports lock-free-or-mutex-guarded
    // increments, e.g. std::atomic<long long> value_{0};
    std::atomic<long long> value_{0};
};

// Run the seeded stress test. Returns the expected total the harness asserted on.
inline long long stress_sum_with_fixed_seed(int iterations, int threads,
                                            uint32_t seed) {
    // TODO(you):
    //   1. Seed std::mt19937 rng(seed); draw a threads x 50 grid of ints in [1,20]
    //      and compute expected_total once.
    //   2. Repeat `iterations` times: for each run, spin up `threads` threads;
    //      each sums its own row into a shared ThreadSafeCounter via add(); join;
    //      assert(counter.get() == expected_total).
    //   3. Return expected_total.
    (void)iterations;
    (void)threads;
    (void)seed;
    return -1;  // wrong sentinel until implemented
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) The counter loses nothing under concurrent increments.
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
        assert(c.get() == static_cast<long long>(kThreads) * kPer);  // 80000
    }

    // 2) add() accumulates correctly single-threaded.
    {
        ThreadSafeCounter c;
        c.add(5);
        c.add(-2);
        c.increment();
        assert(c.get() == 4);
    }

    // 3) The seeded stress harness runs many iterations and asserts its invariant
    //    internally; here we confirm it completes and returns a positive total.
    {
        long long expected = stress_sum_with_fixed_seed(500, 4, 987654321u);
        assert(expected > 0);
        // Same seed -> same expected total (reproducibility).
        long long again = stress_sum_with_fixed_seed(1, 4, 987654321u);
        assert(again == expected);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
