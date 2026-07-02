#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <latch>
#include <semaphore>
#include <thread>
#include <vector>

/*
Exercise -- Day 33: latch / barrier / counting_semaphore
========================================================

Problem:
    Implement two coordination helpers using the C++20 primitives from today.

    1. run_and_wait_with_latch(n_tasks) -> int
         Launch n_tasks worker threads. Each increments a shared atomic counter,
         then signals a std::latch. The calling thread must BLOCK on the latch
         until all n_tasks workers have finished, then return the counter value
         (which must equal n_tasks). Join all threads before returning. You must
         wait via the latch, not by joining before reading the counter.

    2. max_concurrency_under_semaphore(n_threads, permits) -> int
         Launch n_threads that each acquire a std::counting_semaphore initialized
         with `permits`, spend a moment "inside" a critical region, then release.
         Track how many threads are inside simultaneously and return the PEAK.
         With a correct semaphore, the returned peak must never exceed `permits`.

    Fill in the TODO(you) bodies. Do not change the tests. main() aborts on a
    failed assert until your implementations are correct.

Quiz:
Q1: What is the difference between a std::latch and a std::barrier?
A1: A latch is single-use: it counts down to zero once and stays open, modeling a
    one-time "all N happened" gate. A barrier is reusable: a fixed group syncs at
    it each round via arrive_and_wait(), and it auto-resets for the next phase.

Q2: How does a counting_semaphore differ from a mutex?
A2: A mutex has an owner and is binary (locked/unlocked); only the locker may
    unlock. A semaphore is an ownerless permit counter: any thread may release(),
    the count can exceed one, so it bounds concurrency to P holders or signals
    availability, rather than enforcing exclusive ownership.

Q3: To allow at most 3 threads in a section at once, what do you use and how?
A3: A std::counting_semaphore initialized with 3 permits. Each thread acquire()s
    before entering (blocking if all permits are taken) and release()s on exit.

Q4: Why prefer a latch over collecting N futures for "wait for all"?
A4: When you need only the "all done" signal, not each task's result or its
    exceptions: a latch is one atomic counter, far lighter than N future states.
*/

namespace curriculum {

// TODO(you): launch n_tasks threads; each does counter.fetch_add(1) then
// done.count_down(); the caller BLOCKS on done.wait() until the latch opens,
// then returns the counter. Join all threads. Replace this wrong stub.
inline int run_and_wait_with_latch(int n_tasks) {
    (void)n_tasks;
    return -1;  // WRONG sentinel: build the latch, run the workers, wait, count.
}

// TODO(you): launch n_threads that each acquire a counting_semaphore(permits),
// track live occupancy and its peak, then release. Return the peak. Replace the
// wrong stub. Hint: a std::counting_semaphore<> with a runtime `permits` count
// is fine (its template arg is just the MAX; pass a large enough bound).
inline int max_concurrency_under_semaphore(int n_threads, int permits) {
    (void)n_threads;
    (void)permits;
    return 1 << 30;  // WRONG: absurdly high peak so the <= permits assert fails.
}

}  // namespace curriculum

// --- Test harness (do not edit) ---------------------------------------------
static void tests() {
    // Latch: the counter must reach n_tasks, observed AFTER the latch opened.
    {
        assert(curriculum::run_and_wait_with_latch(1) == 1);
        assert(curriculum::run_and_wait_with_latch(8) == 8);
        assert(curriculum::run_and_wait_with_latch(32) == 32);
    }

    // Semaphore: peak simultaneous holders must never exceed the permit count.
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
