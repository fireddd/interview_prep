// Solution -- Day 11: Dining Philosophers, Deadlock-Free
// ======================================================
// Complete reference implementation and answer key for exercise_day_11.cpp.
// Standalone: own includes + main. Builds clean, runs, is ThreadSanitizer-clean.
//
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_11.cpp -o sol11 -pthread
//   clang++ -std=c++20 -fsanitize=thread -g -O1 solution_day_11.cpp -o sol11t -pthread
//
// Two tasks:
//   1) dine_once(): each philosopher must acquire BOTH neighboring forks without
//      deadlock, then record a use on each fork it holds. If any table deadlocks
//      the test hangs; if locking is wrong, fork-use counts are lost.
//   2) guarded_bump(): acquire two mutexes locked in opposite orders on two
//      threads without deadlock, then bump a shared counter (the Citadel case).
//
// Both are solved here with std::scoped_lock, which locks multiple mutexes
// atomically (order-independent, no hold-and-wait, no deadlock).

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <numeric>
#include <thread>
#include <vector>

namespace curriculum {

// Acquire forks[left] and forks[right] with NO deadlock, then increment
// uses[left] and uses[right] while both forks are held. scoped_lock takes both
// atomically regardless of index order, so no circular wait can form.
void dine_once(std::vector<std::mutex>& forks, std::vector<long>& uses,
               int left, int right) {
    std::scoped_lock lk(forks[static_cast<std::size_t>(left)],
                        forks[static_cast<std::size_t>(right)]);
    ++uses[static_cast<std::size_t>(left)];
    ++uses[static_cast<std::size_t>(right)];
}

// Acquire mutexes a and b with NO deadlock, then ++counter. Callers pass a and b
// in OPPOSITE orders on the two threads; scoped_lock makes that safe.
void guarded_bump(std::mutex& a, std::mutex& b, long& counter) {
    std::scoped_lock lk(a, b);
    ++counter;
}

}  // namespace curriculum

static void tests() {
    constexpr int N = 5;           // philosophers / forks
    constexpr int MEALS = 2000;    // meals per philosopher

    // --- Task 1: the dining table never deadlocks and makes full progress ---
    {
        std::vector<std::mutex> forks(N);
        std::vector<long> uses(N, 0);
        std::vector<std::thread> table;
        for (int p = 0; p < N; ++p) {
            table.emplace_back([&, p] {
                int left = p, right = (p + 1) % N;
                for (int m = 0; m < MEALS; ++m)
                    curriculum::dine_once(forks, uses, left, right);
            });
        }
        for (auto& t : table) t.join();   // returns only if there was no deadlock

        // Fork f is used by philosopher f (as left) and philosopher f-1 (as
        // right), MEALS times each -> exactly 2*MEALS uses per fork.
        for (long u : uses) assert(u == 2L * MEALS);
        long total = std::accumulate(uses.begin(), uses.end(), 0L);
        assert(total == 2L * N * MEALS);
    }

    // --- Task 2: two mutexes, opposite orders, no deadlock, no lost update ---
    {
        std::mutex m1, m2;
        long counter = 0;
        constexpr long ITERS = 100000;
        std::thread t1([&] {
            for (long i = 0; i < ITERS; ++i) curriculum::guarded_bump(m1, m2, counter);
        });
        std::thread t2([&] {
            for (long i = 0; i < ITERS; ++i) curriculum::guarded_bump(m2, m1, counter);
        });
        t1.join();
        t2.join();
        assert(counter == 2 * ITERS);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
