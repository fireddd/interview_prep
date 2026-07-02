#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <future>
#include <thread>
#include <vector>

/*
Exercise -- Day 31: std::async and Launch Policies
==================================================

Problem: implement four small functions that pin down std::async's behavior.

    1. async_runs_on_new_thread(): launch a task with launch::async that returns
       the thread id it ran on; return true iff that id differs from the caller's.
    2. deferred_runs_on_caller(): launch a task with launch::deferred that returns
       the thread id it ran on; return true iff that id equals the caller's.
    3. fan_out_sum(xs): use a vector<future<long long>> to compute the sum of
       xs[i]*xs[i] in parallel (launch::async), then fan in by summing the
       futures. Return the total.
    4. stored_futures_are_faster(): time two loops of sleepy tasks -- one that
       STORES futures (parallel) and one that DISCARDS each std::async temporary
       (sequential, because the async-future destructor blocks). Return true iff
       the sequential loop took meaningfully longer (at least 1.5x) than parallel.

Run this file: the asserts in tests() FAIL until every stub is correct.

Quiz:
Q1: What does launch::deferred guarantee about when the task runs?
A1: It runs lazily on the calling thread the first time get()/wait() is called;
    if the future is never touched, the task never runs at all.

Q2: Why can `std::async(std::launch::async, f);` on its own line run serially?
A2: The returned future is a temporary destroyed at the semicolon, and an
    async-future's destructor BLOCKS until the task finishes -- so each iteration
    joins before the next starts. Store the futures to overlap the work.

Q3: How do you tell a deferred future from a ready one without running its side
    effects?
A3: future.wait_for(std::chrono::seconds(0)) returns future_status::deferred for
    a deferred task (and ready/timeout otherwise).
*/


namespace curriculum {

// 1. Return true iff a launch::async task runs on a thread other than the caller.
inline bool async_runs_on_new_thread() {
    // TODO(you): launch a task with std::launch::async that returns
    //   std::this_thread::get_id(); compare to the caller's id.
    return false;  // wrong sentinel: async SHOULD use a new thread
}

// 2. Return true iff a launch::deferred task runs on the calling thread.
inline bool deferred_runs_on_caller() {
    // TODO(you): launch a task with std::launch::deferred that returns
    //   std::this_thread::get_id(); it runs on THIS thread when you get() it.
    return false;  // wrong sentinel: deferred SHOULD run on the caller
}

// 3. Parallel sum of squares via a vector of futures.
inline long long fan_out_sum(const std::vector<int>& xs) {
    // TODO(you): for each x, std::async(std::launch::async, ...) a task that
    //   returns (long long)x*x; store the futures; sum their .get() values.
    (void)xs;
    return -1;  // wrong sentinel
}

// 4. Return true iff storing futures beats discarding them by >= 1.5x.
inline bool stored_futures_are_faster() {
    // TODO(you): pick tasks = max(4u, hardware_concurrency()), each sleeping
    //   ~20ms. Time loop A (store futures, then get all) and loop B (discard
    //   each std::async temporary). Return sequential_ms >= parallel_ms * 3 / 2.
    return false;  // wrong sentinel
}

}  // namespace curriculum


static void tests() {
    assert(curriculum::async_runs_on_new_thread());
    assert(curriculum::deferred_runs_on_caller());

    std::vector<int> xs{1, 2, 3, 4, 5, 6, 7, 8, 9, 10};
    long long expected = 0;
    for (int x : xs) expected += static_cast<long long>(x) * x;  // 385
    assert(curriculum::fan_out_sum(xs) == expected);

    assert(curriculum::stored_futures_are_faster());
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
