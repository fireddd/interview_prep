#include <atomic>
#include <cassert>
#include <cstdio>
#include <latch>
#include <semaphore>
#include <thread>
#include <vector>

/*
Exercise - Day 6: Semaphores (bounding concurrency)
===================================================

Problem:
    A std::counting_semaphore holds a fixed number of PERMITS. acquire() takes a
    permit (blocking if none are left); release() returns one. That bounds how
    many threads may be inside a region at once -- a connection pool, a concurrency
    cap, etc. Implement two functions in namespace curriculum:

    1. exhausts_at_capacity(permits)  [single-threaded, deterministic]
         Given a fresh semaphore with `permits` permits, take all of them, verify
         the pool is now empty (a non-blocking try_acquire() must FAIL), then
         release one and verify a blocking acquire() succeeds again. Return true
         iff the pool behaved exactly like a capacity-`permits` resource.

    2. max_concurrent(n_threads, permits)  [multithreaded invariant]
         Launch n_threads workers that each enter a region guarded by the
         semaphore. Track and return the high-water mark of threads inside at
         once. With the permit correctly acquired/released, that mark can NEVER
         exceed `permits`.

    Fill in the cores marked // TODO(you). The tests() harness fails until the
    semaphore is used correctly. Do NOT peek at solutions/solution_day_06.cpp.

Quiz:
Q1: How does a counting_semaphore differ from a mutex?
A1: A mutex allows exactly one holder and must be released by the thread that
    locked it. A counting_semaphore holds N permits (up to N concurrent holders),
    and a permit may be released by a DIFFERENT thread than acquired it -- so it
    also works as a cross-thread signal.

Q2: try_acquire() on an EXHAUSTED semaphore -- can it wrongly succeed?
A2: No. It may fail spuriously (a false negative), but it never returns true when
    no permit is available. So "exhausted => try_acquire()==false" is guaranteed,
    which is why the deterministic test checks failure, and uses blocking
    acquire() (not try_acquire) for the case that must succeed.

Q3: Why assert the INVARIANT max <= permits rather than an exact concurrency?
A3: The exact peak is timing-dependent; the always-true property a semaphore
    guarantees is "never more than `permits` inside at once".
*/


namespace curriculum {

// (1) Single-threaded capacity check. Returns true iff the semaphore behaves as
// a resource pool of exactly `permits` permits. Precondition: permits >= 1.
bool exhausts_at_capacity(int permits) {
    std::counting_semaphore<64> pool(permits);
    // TODO(you): acquire all `permits` permits (each blocking acquire() must
    // return promptly since permits are available). Then the pool is empty, so
    // pool.try_acquire() must return FALSE. Release one permit, then a blocking
    // acquire() must succeed again. Return true only if try_acquire() failed on
    // the empty pool.
    (void)pool;
    return false;  // stub: reports the pool never bounds capacity
}

// (2) Multithreaded invariant: at most `permits` threads inside the region.
int max_concurrent(int n_threads, int permits) {
    std::counting_semaphore<64> pool(permits);
    std::latch start(1);                 // release all workers together
    std::atomic<int> inside{0};
    std::atomic<int> max_inside{0};
    std::atomic<long long> sink{0};

    std::vector<std::thread> ts;
    ts.reserve(n_threads);
    for (int i = 0; i < n_threads; ++i) {
        ts.emplace_back([&] {
            start.wait();
            // TODO(you): acquire a permit from `pool` before entering the region.

            int now = inside.fetch_add(1, std::memory_order_relaxed) + 1;
            int prev = max_inside.load(std::memory_order_relaxed);
            while (now > prev &&
                   !max_inside.compare_exchange_weak(prev, now,
                                                     std::memory_order_relaxed)) {}
            for (int k = 0; k < 2000; ++k)          // brief hold to build overlap
                sink.fetch_add(inside.load(std::memory_order_relaxed),
                               std::memory_order_relaxed);
            inside.fetch_sub(1, std::memory_order_relaxed);

            // TODO(you): release the permit back to `pool`.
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

    // 1) Deterministic capacity behavior (single-threaded).
    assert(exhausts_at_capacity(1) == true);
    assert(exhausts_at_capacity(3) == true);
    assert(exhausts_at_capacity(8) == true);

    // 2) Invariant under contention: the peak never exceeds the permit count.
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
        int m = max_concurrent(8, 1);   // permits==1 behaves like a mutex
        assert(m == 1);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
