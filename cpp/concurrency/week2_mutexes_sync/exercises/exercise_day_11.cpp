// Exercise -- Day 11: Dining Philosophers, Deadlock-Free
// ======================================================
// Fill in the two TODO(you) functions so tests() passes. Do not edit tests() or
// main(). With the stubs as shipped, tests() FAILS at an assertion -- expected.
// Make it print "All tests passed."
//
//   clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_11.cpp -o ex11 -pthread
//   ./ex11        # fails on an assert until you implement the stubs
//
// WARNING: a WRONG implementation can HANG (that is a deadlock -- exactly the bug
// this lesson is about). If ./ex11 never returns, you introduced a circular
// wait. The correct implementations below never hang.
//
// Reference answer: solutions/solution_day_11.cpp (open it only after trying).
//
// TASK 1 -- dine_once():
//   Each philosopher p uses forks[p] (left) and forks[(p+1)%N] (right). A fork is
//   a std::mutex shared by two neighbors. Acquire BOTH forks with no deadlock,
//   then increment uses[left] and uses[right] WHILE both forks are held. The
//   count uses[f] is only safe when you hold forks[f], so correct locking is
//   what keeps the totals exact. Deadlock-free options:
//     - lock the LOWER index first (resource ordering), or
//     - std::scoped_lock(forks[left], forks[right])  (locks both atomically).
//
// TASK 2 -- guarded_bump():
//   Acquire mutexes a and b, then ++counter. The two test threads pass a and b
//   in OPPOSITE orders, so naive "lock a then b" DEADLOCKS. Fix it (scoped_lock,
//   or always lock the same one first).
//
// QUIZ (answer before you code)
//   Q1: Name the four Coffman conditions. Which does resource ordering break?
//   A1: Mutual exclusion, hold-and-wait, no preemption, circular wait. Ordering
//       (lock the lower index first) breaks CIRCULAR WAIT.
//
//   Q2: How does std::scoped_lock(m1, m2) avoid deadlock even if another thread
//       does std::scoped_lock(m2, m1)?
//   A2: It locks all mutexes as one all-or-nothing step (the std::lock algorithm:
//       lock/try_lock/back-off), so it never holds one while blocked on another
//       -- hold-and-wait never arises, order is irrelevant.
//
//   Q3: try_lock + backoff never deadlocks. What failure can it still hit?
//   A3: Livelock -- all threads grab-and-release in lockstep, forever busy but
//       making no progress. Randomized/staggered backoff avoids it.
//
//   Q4: Your solution is deadlock-free but one philosopher never eats. What is
//       that, and how do you fix it?
//   A4: Starvation (no bounded waiting). Add an arbitrator -- e.g. a counting
//       semaphore seating at most N-1 philosophers -- so a seat always frees and
//       no one waits indefinitely.

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <numeric>
#include <thread>
#include <vector>

namespace curriculum {

// TASK 1: acquire both forks deadlock-free, then bump both use counts.
void dine_once(std::vector<std::mutex>& forks, std::vector<long>& uses,
               int left, int right) {
    // TODO(you): lock forks[left] and forks[right] WITHOUT deadlock (lower index
    //            first, or std::scoped_lock), then ++uses[left]; ++uses[right];
    //            while both are held. Stub does nothing -> counts stay 0 -> fail.
    (void)forks;
    (void)uses;
    (void)left;
    (void)right;
}

// TASK 2: acquire a and b deadlock-free, then ++counter.
void guarded_bump(std::mutex& a, std::mutex& b, long& counter) {
    // TODO(you): lock a and b without deadlock (callers pass them in opposite
    //            orders), then ++counter;  Stub does nothing -> counter stays 0.
    (void)a;
    (void)b;
    (void)counter;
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
