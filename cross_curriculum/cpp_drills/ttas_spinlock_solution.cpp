// ttas_spinlock_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread ttas_spinlock_solution.cpp
//
// Drill: a test-and-test-and-set (TTAS) spinlock. A plain test-and-set spinlock
// hammers the cache line with an atomic RMW on every spin, so the line ping-pongs
// between cores (MESI). TTAS first spins on a plain relaxed LOAD (shared, cheap)
// and only attempts the exchange when the lock LOOKS free -- far less coherence
// traffic under contention. This is the "write a spinlock" question at HRT, Jump,
// Optiver/IMC, Citadel Securities, Tower, Headlands, Flow Traders.
//
// Correctness: acquire on the winning exchange + release on unlock give the
// critical section its happens-before edges, so increments never tear.

#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

namespace drill {

class TtasSpinlock {
public:
    void lock() {
        for (;;) {
            // TEST: spin on a cheap relaxed load while the lock looks held. No
            // RMW here, so the line can stay Shared across spinning cores.
            while (locked_.load(std::memory_order_relaxed)) {
                // (a real impl would emit a CPU pause/yield hint here)
            }
            // TEST-AND-SET: only now try to claim it. acquire orders the
            // critical section after the successful exchange.
            if (!locked_.exchange(true, std::memory_order_acquire)) return;
            // lost the race -> back to spinning on the load.
        }
    }
    void unlock() {
        // release publishes the critical section's writes to the next acquirer.
        locked_.store(false, std::memory_order_release);
    }
private:
    std::atomic<bool> locked_{false};
};

}  // namespace drill

static void tests() {
    using drill::TtasSpinlock;
    TtasSpinlock lk;
    long long counter = 0;                 // plain int: only the lock protects it
    std::atomic<int> occupancy{0};         // how many threads are inside the CS
    std::atomic<bool> two_inside{false};   // set if mutual exclusion is violated
    constexpr int kThreads = 8;
    constexpr int kPer = 50000;

    std::vector<std::thread> ts;
    ts.reserve(kThreads);
    for (int i = 0; i < kThreads; ++i) {
        ts.emplace_back([&] {
            for (int n = 0; n < kPer; ++n) {
                lk.lock();
                // ---- critical section ----
                // If the lock works, occupancy is always exactly 1 in here.
                // The atomic occupancy check is well-defined even when the lock
                // is broken, so a no-op lock is DETECTED (not undefined behavior).
                if (occupancy.fetch_add(1, std::memory_order_relaxed) + 1 != 1)
                    two_inside.store(true, std::memory_order_relaxed);
                ++counter;                 // non-atomic RMW guarded only by the lock
                occupancy.fetch_sub(1, std::memory_order_relaxed);
                // ---- end critical section ----
                lk.unlock();
            }
        });
    }
    for (auto& t : ts) t.join();

    assert(!two_inside.load() &&
           "mutual exclusion violated: two threads were inside the critical section");
    assert(counter == static_cast<long long>(kThreads) * kPer &&
           "lost updates: the spinlock did not enforce mutual exclusion");
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
