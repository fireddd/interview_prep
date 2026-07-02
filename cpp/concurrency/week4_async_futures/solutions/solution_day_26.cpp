#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

/*
Solution -- Day 26: Lock-Free Concepts (CAS, progress, a spinlock)
=================================================================

Reference implementation for exercise_day_26.cpp. cas_increment is a
compare_exchange_weak retry loop; Spinlock is mutual exclusion built from
std::atomic<bool> with acquire on lock() and release on unlock(). The tests are
identical to the exercise and pass here.
*/


namespace curriculum {

// Atomic increment via a CAS retry loop. relaxed is sufficient: this counter
// guards no other memory, and the compare_exchange re-reads/re-checks atomically.
inline int cas_increment(std::atomic<int>& c) {
    int old = c.load(std::memory_order_relaxed);
    // weak may fail spuriously but is cheaper on LL/SC hardware; in a loop a
    // spurious failure just costs one more iteration. On failure, compare_exchange
    // reloads `old` with the current value, so we simply loop and retry.
    while (!c.compare_exchange_weak(old, old + 1,
                                    std::memory_order_relaxed,
                                    std::memory_order_relaxed)) {
        // old refreshed; retry.
    }
    return old + 1;
}

// Spinlock from std::atomic<bool>. false = free, true = held.
class Spinlock {
public:
    void lock() {
        bool expected = false;
        // Try to flip false->true. ACQUIRE on success synchronizes-with the
        // previous holder's release-unlock, so we observe its critical-section
        // writes. On failure we reset expected (compare_exchange overwrote it
        // with the current value, true) and keep spinning. weak is fine here --
        // a spurious failure just spins one more time.
        while (!held_.compare_exchange_weak(expected, true,
                                            std::memory_order_acquire,
                                            std::memory_order_relaxed)) {
            expected = false;
            // Read-only spin until the lock looks free again, to avoid hammering
            // the cache line with failing CAS attempts.
            while (held_.load(std::memory_order_relaxed)) { /* spin */ }
        }
    }

    void unlock() {
        // RELEASE: publish everything written in the critical section to the next
        // thread that acquires the lock.
        held_.store(false, std::memory_order_release);
    }

private:
    std::atomic<bool> held_{false};
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) Single-threaded: cas_increment returns the running new value.
    {
        std::atomic<int> c{0};
        assert(cas_increment(c) == 1);
        assert(cas_increment(c) == 2);
        assert(cas_increment(c) == 3);
        assert(c.load() == 3);
    }

    // 2) Under contention: N threads x M increments == N*M exactly (no lost RMW).
    {
        constexpr int kThreads = 8, kIters = 20000;
        std::atomic<int> c{0};
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kIters; ++i) cas_increment(c);
            });
        for (auto& th : ts) th.join();
        assert(c.load() == kThreads * kIters);
    }

    // 3) The Spinlock must give mutual exclusion over a PLAIN (non-atomic) long.
    {
        constexpr int kThreads = 8, kIters = 20000;
        Spinlock sl;
        long counter = 0;
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kIters; ++i) {
                    sl.lock();
                    ++counter;          // protected critical section
                    sl.unlock();
                }
            });
        for (auto& th : ts) th.join();
        assert(counter == static_cast<long>(kThreads) * kIters);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
