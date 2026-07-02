#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

/*
Solution - Day 36: Processes vs Threads
=======================================
Reference implementation for exercise_day_36.cpp. Standalone; compiles, runs,
prints "All tests passed."
*/

namespace curriculum {

int shared_counter_total(int num_threads, int per_thread) {
    std::atomic<int> counter{0};   // ONE variable, shared by every thread
    std::vector<std::thread> threads;
    threads.reserve(static_cast<std::size_t>(num_threads));
    for (int t = 0; t < num_threads; ++t) {
        threads.emplace_back([&counter, per_thread] {
            for (int i = 0; i < per_thread; ++i)
                counter.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& th : threads) th.join();
    return counter.load();
}

int child_after_fork(int parent_value) {
    // parent_value arrives BY VALUE -- a private copy, like a forked child's
    // memory. Mutating it here cannot touch the caller's original.
    int child_copy = parent_value;
    child_copy += 42;
    return child_copy;
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    assert(shared_counter_total(4, 10000) == 40000);
    assert(shared_counter_total(1, 5) == 5);
    assert(shared_counter_total(8, 0) == 0);

    int parent_value = 100;
    int child_value = child_after_fork(parent_value);
    assert(child_value == 142);
    assert(parent_value == 100);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
