#include <algorithm>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <future>
#include <thread>
#include <vector>

/*
Solution -- Day 31: std::async and Launch Policies
==================================================

Full working reference for exercise_day_31.cpp.
*/


namespace curriculum {

using Clock = std::chrono::steady_clock;

// 1. launch::async runs on a new thread: its reported id differs from ours.
inline bool async_runs_on_new_thread() {
    const std::thread::id caller = std::this_thread::get_id();
    std::future<std::thread::id> f =
        std::async(std::launch::async,
                   [] { return std::this_thread::get_id(); });
    return f.get() != caller;
}

// 2. launch::deferred runs lazily on the calling thread at get().
inline bool deferred_runs_on_caller() {
    const std::thread::id caller = std::this_thread::get_id();
    std::future<std::thread::id> f =
        std::async(std::launch::deferred,
                   [] { return std::this_thread::get_id(); });
    return f.get() == caller;
}

// 3. Fan out squares into futures, fan in by summing.
inline long long fan_out_sum(const std::vector<int>& xs) {
    std::vector<std::future<long long>> futures;
    futures.reserve(xs.size());
    for (int x : xs) {
        futures.push_back(std::async(std::launch::async, [x] {
            return static_cast<long long>(x) * x;
        }));
    }
    long long total = 0;
    for (auto& f : futures) total += f.get();
    return total;
}

// 4. Stored futures overlap; discarded temporaries serialize (blocking dtor).
inline bool stored_futures_are_faster() {
    unsigned hw = std::thread::hardware_concurrency();
    if (hw == 0) hw = 4;
    const int tasks = std::max(4u, hw);
    const auto nap = std::chrono::milliseconds(20);
    auto work = [nap] { std::this_thread::sleep_for(nap); return 1; };

    auto elapsed_ms = [](Clock::time_point start) {
        return std::chrono::duration_cast<std::chrono::milliseconds>(
                   Clock::now() - start)
            .count();
    };

    // Parallel: launch all, store futures, then join by getting.
    auto t0 = Clock::now();
    {
        std::vector<std::future<int>> futs;
        futs.reserve(tasks);
        for (int i = 0; i < tasks; ++i)
            futs.push_back(std::async(std::launch::async, work));
        for (auto& f : futs) f.get();
    }
    const long long parallel_ms = elapsed_ms(t0);

    // Sequential: each temporary future's blocking destructor joins at the ';'.
    auto t1 = Clock::now();
    for (int i = 0; i < tasks; ++i) {
        // (void) only silences [[nodiscard]]; the temporary future's blocking
        // destructor at this ';' is what serializes the loop.
        (void)std::async(std::launch::async, work);
    }
    const long long sequential_ms = elapsed_ms(t1);

    return sequential_ms >= parallel_ms * 3 / 2;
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
