#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

/*
Exercise - Day 1: Concurrency Fundamentals
==========================================

Problem:
    You saw in the lesson that `counter = counter + 1` run by several threads
    loses updates (a data race). Fix it two ways and prove both are correct.

    Implement the two functions in namespace curriculum:

    1. race_free_total(n_threads, per_thread)
         Launch n_threads std::threads. Each thread increments a SHARED counter
         `per_thread` times. Use std::atomic (fetch_add) so no update is lost.
         Join all threads and return the final total. It MUST equal
         n_threads * per_thread on every run.

    2. parallel_sum(values, n_threads)
         Sum `values` using n_threads threads working on disjoint chunks (no two
         threads touch the same element, so no synchronization is needed on the
         data itself). Combine the partial sums and return the total. It MUST
         equal the plain single-threaded sum.

    The tests() harness below fails until both are correct. Do NOT peek at
    solutions/solution_day_01.cpp until you've tried.

Quiz:
Q1: Why is `++counter` (or `counter = counter + 1`) a data race across threads?
A1: it is load-modify-store, three steps that can interleave; two threads can
    read the same old value and both store value+1, losing one increment.

Q2: A data race in C++ is not merely "a wrong number." What is it, formally?
A2: Undefined Behavior -- the standard makes no guarantee about the program at
    all, so the compiler may reorder/cache accesses and results are unbounded.

Q3: Why does parallel_sum need NO lock on the vector while race_free_total does?
A3: parallel_sum gives each thread a disjoint range (no shared writes), so there
    is no conflict; race_free_total has all threads writing ONE counter.

Q4: Concurrency vs parallelism in one line each?
A4: concurrency = multiple tasks in progress over a period; parallelism = tasks
    executing at the same instant (needs more than one core).
*/


namespace curriculum {

// TODO(you): use std::atomic<long long> + fetch_add so no increment is lost.
long long race_free_total(int n_threads, int per_thread) {
    (void)n_threads;
    (void)per_thread;
    return -1;  // wrong sentinel: replace with the real parallel increment
}

// TODO(you): split `values` into n_threads disjoint chunks, sum each chunk on
// its own thread, then add the partial sums. No lock needed (disjoint ranges).
long long parallel_sum(const std::vector<long long>& values, int n_threads) {
    (void)values;
    (void)n_threads;
    return -1;  // wrong sentinel: replace with the real parallel sum
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) Atomic counter never loses updates.
    assert(race_free_total(4, 10000) == 40000);
    assert(race_free_total(8, 50000) == 400000);
    assert(race_free_total(1, 0) == 0);

    // 2) parallel_sum matches the single-threaded sum.
    std::vector<long long> v;
    long long expected = 0;
    for (int i = 1; i <= 10000; ++i) { v.push_back(i); expected += i; }
    assert(parallel_sum(v, 4) == expected);
    assert(parallel_sum(v, 7) == expected);   // n_threads need not divide size
    assert(parallel_sum({}, 4) == 0);         // empty input
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
