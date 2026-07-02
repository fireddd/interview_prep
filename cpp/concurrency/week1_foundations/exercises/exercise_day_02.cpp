#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Exercise -- Day 2: Threading Basics
===================================

Problem:
    std::thread cannot return a value, and its arguments are decay-COPIED. Prove
    you understand both by implementing two functions in namespace curriculum:

    1. worker_sum(n)
         Launch exactly ONE std::thread that computes sum(1..n) into a captured
         `result` slot (by reference). join() it, then return result. The join()
         is the happens-before edge that makes reading `result` safe.

    2. add_via_ref(start, deltas)
         Start with `start`. Launch ONE thread per element of `deltas`; each adds
         its own delta into a SHARED int passed by std::ref, protected by a shared
         std::mutex. Join all, return the final int (= start + sum(deltas)).

    The tests() harness fails until both are correct. Do NOT peek at
    solutions/solution_day_02.cpp until you've tried.

Quiz:
Q1: Why can you read `result` without a lock after join() in worker_sum?
A1: join() establishes a happens-before edge: everything the worker did before it
    returned is visible to the joining thread afterwards, so the read is not a race.

Q2: Passing a plain `int&` to std::thread's constructor won't even compile. Why,
    and what does std::ref change?
A2: thread decay-COPIES its args, so it would try to bind the callee's int& to a
    copy -- rejected. std::ref wraps a reference_wrapper the thread copies cheaply
    while still referring to YOUR variable, giving genuine shared mutable state.

Q3: In add_via_ref the threads share one int -- why is the mutex required?
A3: concurrent `shared += delta` is load-modify-store; unsynchronized it is a data
    race (UB, lost updates). The mutex serializes each add into one atomic step.
*/


namespace curriculum {

// TODO(you): launch one std::thread that writes sum(1..n) into `result`, join it,
// then return result. (join() before the read is what makes it race-free.)
long long worker_sum(int n) {
    (void)n;
    return -1;  // wrong sentinel: replace with the real single-worker sum
}

// TODO(you): one thread per delta; each locks a shared std::mutex and adds its
// delta into a shared int passed by std::ref. Join all; return the shared int.
int add_via_ref(int start, const std::vector<int>& deltas) {
    (void)start;
    (void)deltas;
    return -1;  // wrong sentinel: replace with the real std::ref accumulation
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) result comes back through the captured slot after join().
    assert(worker_sum(0) == 0);
    assert(worker_sum(1) == 1);
    assert(worker_sum(1000) == 500500);
    assert(worker_sum(100000) == 5000050000LL);

    // 2) many threads add into one shared int (std::ref + mutex).
    assert(add_via_ref(0, {}) == 0);
    assert(add_via_ref(10, {1, 2, 3, 4}) == 20);
    std::vector<int> ones(500, 1);
    assert(add_via_ref(7, ones) == 507);
    std::vector<int> mixed{5, -3, 8, -1, 10};
    assert(add_via_ref(100, mixed) == 119);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
