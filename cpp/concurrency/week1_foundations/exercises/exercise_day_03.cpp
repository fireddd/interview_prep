#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Exercise -- Day 3: Mutexes and RAII Locks
=========================================

Problem:
    Day 1 lost updates because `++value_` across threads is an unsynchronized
    read-modify-write. Fix it with a mutex. Implement, in namespace curriculum:

    1. Counter::increment()
         Take Counter::mu_ (use a std::lock_guard) and apply exactly one
         increment to value_. get() is already written for you -- do NOT touch it.
         The invariant: every increment is applied exactly once. The primitive
         that protects value_ is mu_, and EVERY access holds mu_.

    2. concurrent_total(threads, per)
         Create one Counter. Launch `threads` std::threads; each calls
         increment() `per` times. Join all, return counter.get(). It MUST equal
         threads*per on every run.

    The tests() harness fails until both are correct (the stub leaves counts at 0).
    Do NOT peek at solutions/solution_day_03.cpp until you've tried.

Quiz:
Q1: Why does an unguarded `++value_` lose updates across threads?
A1: it is load-modify-store; two threads can read the same old value and both
    store old+1, so one increment vanishes. It is also a data race == UB.

Q2: Why use std::lock_guard instead of manual mu_.lock()/unlock()?
A2: RAII: the guard's destructor unlocks on EVERY exit path, including an
    exception mid-critical-section, so the mutex is never stranded (deadlock).

Q3: get() is const yet locks mu_. How, and why lock a read at all?
A3: mu_ is `mutable`, so a const method may lock it. Reading value_ concurrently
    with a writer is still a data race, so the read must hold the lock too.
*/


namespace curriculum {

// A counter whose invariant ("every increment applied exactly once") is protected
// by mu_. Rule: touch value_ ONLY while holding mu_.
class Counter {
public:
    void increment() {
        // TODO(you): lock mu_ with a std::lock_guard, then ++value_.
        // (The stub does nothing, so counts come out 0 and the tests fail.)
    }
    long long get() const {
        std::lock_guard<std::mutex> lk(mu_);
        return value_;
    }
private:
    mutable std::mutex mu_;   // mutable: get() is const but must still lock
    long long value_ = 0;
};

// TODO(you): hammer one Counter from `threads` threads, `per` increments each;
// join all; return counter.get().
long long concurrent_total(int threads, int per) {
    (void)threads;
    (void)per;
    return -1;  // wrong sentinel: replace with the real contended count
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // Direct: a single Counter under contention loses nothing.
    Counter c;
    c.increment();
    c.increment();
    assert(c.get() == 2);

    // concurrent_total == threads * per, every run.
    assert(concurrent_total(1, 0) == 0);
    assert(concurrent_total(4, 10000) == 40000);
    assert(concurrent_total(8, 25000) == 200000);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
