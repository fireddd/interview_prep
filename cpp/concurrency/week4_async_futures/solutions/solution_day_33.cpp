#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <latch>
#include <semaphore>
#include <thread>
#include <vector>

/*
Solution -- Day 33: latch / barrier / counting_semaphore
========================================================

Reference implementation of the two coordination helpers.

run_and_wait_with_latch launches N workers that each bump an atomic counter and
count_down a std::latch; the caller blocks on latch.wait() until all have
finished, then returns the counter. The latch (not the join) provides the
"all done" synchronization; the count_down happens-before wait() returns, so the
counter read is safe.

max_concurrency_under_semaphore bounds a critical region with a
counting_semaphore of `permits`. Each thread acquire()s, records live occupancy
and updates a peak, then release()s. The peak can never exceed `permits`.
Standalone: compile and run for "All tests passed."
*/

namespace curriculum {

int run_and_wait_with_latch(int n_tasks) {
    std::latch done(n_tasks);
    std::atomic<int> counter{0};

    std::vector<std::thread> workers;
    workers.reserve(n_tasks);
    for (int i = 0; i < n_tasks; ++i) {
        workers.emplace_back([&counter, &done] {
            counter.fetch_add(1, std::memory_order_relaxed);  // latch orders it
            done.count_down();
        });
    }

    done.wait();  // block until all n_tasks count_down()s -> all workers done
    int result = counter.load(std::memory_order_relaxed);

    for (auto& w : workers) w.join();
    return result;
}

int max_concurrency_under_semaphore(int n_threads, int permits) {
    // Template arg is the MAX possible count; a generous fixed bound is fine and
    // the runtime initial count is `permits`. LeastMaxValue must be >= permits.
    std::counting_semaphore<1024> slots(permits);

    std::atomic<int> inside{0};
    std::atomic<int> peak{0};

    std::vector<std::thread> threads;
    threads.reserve(n_threads);
    for (int i = 0; i < n_threads; ++i) {
        threads.emplace_back([&slots, &inside, &peak] {
            slots.acquire();  // blocks while all permits are taken
            int now = inside.fetch_add(1, std::memory_order_relaxed) + 1;
            int seen = peak.load(std::memory_order_relaxed);
            while (now > seen &&
                   !peak.compare_exchange_weak(seen, now,
                                               std::memory_order_relaxed)) {
                // seen refreshed to current peak; retry if we still beat it.
            }
            std::this_thread::sleep_for(std::chrono::milliseconds(3));
            inside.fetch_sub(1, std::memory_order_relaxed);
            slots.release();  // return the permit; may wake a waiter
        });
    }
    for (auto& t : threads) t.join();
    return peak.load(std::memory_order_relaxed);
}

}  // namespace curriculum

// --- Test harness (identical to the exercise) --------------------------------
static void tests() {
    {
        assert(curriculum::run_and_wait_with_latch(1) == 1);
        assert(curriculum::run_and_wait_with_latch(8) == 8);
        assert(curriculum::run_and_wait_with_latch(32) == 32);
    }

    {
        int peak2 = curriculum::max_concurrency_under_semaphore(10, 2);
        assert(peak2 >= 1 && peak2 <= 2);

        int peak3 = curriculum::max_concurrency_under_semaphore(12, 3);
        assert(peak3 >= 1 && peak3 <= 3);

        int peak1 = curriculum::max_concurrency_under_semaphore(6, 1);
        assert(peak1 == 1);  // one permit == mutual exclusion
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
