#include <atomic>
#include <cassert>
#include <cstdio>
#include <latch>
#include <semaphore>
#include <thread>
#include <vector>

/*
Solution - Day 6: Semaphores (bounding concurrency)
===================================================
Complete reference for exercise_day_06.cpp. Standalone: compiles, runs, and
prints "All tests passed."

exhausts_at_capacity(): drains all permits, confirms the empty pool's
try_acquire() fails (guaranteed -- try_acquire never succeeds with no permit),
then confirms a permit becomes available again after release().

max_concurrent(): each worker acquires a permit before the region and releases
after, so the semaphore caps how many are inside at once -- the observed peak
never exceeds `permits`.
*/


namespace curriculum {

bool exhausts_at_capacity(int permits) {
    std::counting_semaphore<64> pool(permits);
    for (int i = 0; i < permits; ++i)
        pool.acquire();                 // permits available -> returns promptly
    bool empty_fails = !pool.try_acquire();  // exhausted -> guaranteed false
    pool.release();                     // hand one permit back
    pool.acquire();                     // now available -> succeeds w/o blocking
    return empty_fails;
}

int max_concurrent(int n_threads, int permits) {
    std::counting_semaphore<64> pool(permits);
    std::latch start(1);
    std::atomic<int> inside{0};
    std::atomic<int> max_inside{0};
    std::atomic<long long> sink{0};

    std::vector<std::thread> ts;
    ts.reserve(n_threads);
    for (int i = 0; i < n_threads; ++i) {
        ts.emplace_back([&] {
            start.wait();
            pool.acquire();               // at most `permits` threads past here

            int now = inside.fetch_add(1, std::memory_order_relaxed) + 1;
            int prev = max_inside.load(std::memory_order_relaxed);
            while (now > prev &&
                   !max_inside.compare_exchange_weak(prev, now,
                                                     std::memory_order_relaxed)) {}
            for (int k = 0; k < 2000; ++k)
                sink.fetch_add(inside.load(std::memory_order_relaxed),
                               std::memory_order_relaxed);
            inside.fetch_sub(1, std::memory_order_relaxed);

            pool.release();               // return the permit (a different thread
                                          // than the next acquirer may take it)
        });
    }
    start.count_down();
    for (auto& t : ts) t.join();
    return max_inside.load();
}

}  // namespace curriculum


static void tests() {
    using curriculum::exhausts_at_capacity;
    using curriculum::max_concurrent;

    assert(exhausts_at_capacity(1) == true);
    assert(exhausts_at_capacity(3) == true);
    assert(exhausts_at_capacity(8) == true);

    {
        int m = max_concurrent(12, 3);
        assert(m >= 1);
        assert(m <= 3);
    }
    {
        int m = max_concurrent(16, 4);
        assert(m >= 1);
        assert(m <= 4);
    }
    {
        int m = max_concurrent(8, 1);
        assert(m == 1);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
