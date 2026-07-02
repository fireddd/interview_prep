#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

/*
Exercise -- Day 26: Lock-Free Concepts (CAS, progress, a spinlock)
=================================================================

Problem:
    Implement two building blocks of lock-free code, then let the tests prove
    they are correct under contention.

    1. cas_increment(std::atomic<int>& c): atomically add 1 using a
       compare-and-swap RETRY LOOP (not fetch_add), and return the NEW value.
       This is the general pattern for "new value depends on old value."

    2. Spinlock: mutual exclusion built from a std::atomic<bool> using
       compare_exchange, with correct acquire/release memory ordering.
         - lock():   spin until you flip the flag from false to true.
         - unlock(): publish the flag back to false.

    The tests spawn many threads. If your ordering or your loop is wrong, the
    final counts will not match and the asserts will fire.

Quiz:
Q1: compare_exchange_weak(expected, desired) returns false. What just happened
    to your local variable `expected`?
A1: It was overwritten with the CURRENT value of the atomic, so your retry loop
    can immediately try again with the fresh value -- no separate reload needed.

Q2: Why weak (not strong) inside the CAS loop?
A2: weak may fail spuriously but is cheaper on LL/SC hardware (ARM/Power); inside
    a loop a spurious failure just costs one extra iteration, so weak wins.

Q3: A CAS retry loop is lock-free. Is it wait-free? Why not?
A3: No. Lock-free means the SYSTEM always advances (some thread's CAS succeeds).
    But one unlucky thread can keep losing the race and retry unboundedly, so it
    is not wait-free (which requires EVERY thread to finish in bounded steps).

Q4: Why acquire in lock() and release in unlock()?
A4: unlock()'s release publishes everything written in the critical section;
    the next lock()'s acquire synchronizes-with it, so the incoming holder sees a
    consistent view. Together they form the happens-before barrier that makes the
    critical section mutually exclusive AND correctly ordered.

Q5: When would you use fetch_add instead of this CAS loop?
A5: When the update is a plain read-modify-write the hardware supports directly.
    fetch_add is a single wait-free instruction; prefer it -- it cannot starve.
*/


namespace curriculum {

// TODO(you): implement an atomic increment using a compare_exchange retry loop.
// Return the new (incremented) value. Do NOT use fetch_add here -- the point is
// to practice the CAS loop. Choose memory_order_relaxed (this counter guards no
// other memory) and compare_exchange_weak.
inline int cas_increment(std::atomic<int>& c) {
    (void)c;
    return -1;  // wrong sentinel: replace with the CAS loop.
}

// A spinlock built from std::atomic<bool>. false = free, true = held.
class Spinlock {
public:
    // TODO(you): spin using compare_exchange until you flip held_ false->true.
    // Use acquire ordering on success so you see the previous holder's writes.
    void lock() {
        // Replace this empty body with a correct CAS spin.
    }

    // TODO(you): release the lock. Use release ordering so your critical-section
    // writes are published to the next thread that acquires.
    void unlock() {
        // Replace this empty body with a correct store.
    }

private:
    std::atomic<bool> held_{false};
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) Single-threaded: cas_increment returns the running new value.
    {
        std::atomic<int> c{0};
        assert(cas_increment(c) == 1);
        assert(cas_increment(c) == 2);
        assert(cas_increment(c) == 3);
        assert(c.load() == 3);
    }

    // 2) Under contention: N threads x M increments == N*M exactly (no lost RMW).
    {
        constexpr int kThreads = 8, kIters = 20000;
        std::atomic<int> c{0};
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kIters; ++i) cas_increment(c);
            });
        for (auto& th : ts) th.join();
        assert(c.load() == kThreads * kIters);
    }

    // 3) The Spinlock must give mutual exclusion over a PLAIN (non-atomic) long.
    {
        constexpr int kThreads = 8, kIters = 20000;
        Spinlock sl;
        long counter = 0;
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kIters; ++i) {
                    sl.lock();
                    ++counter;          // protected critical section
                    sl.unlock();
                }
            });
        for (auto& th : ts) th.join();
        assert(counter == static_cast<long>(kThreads) * kIters);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
