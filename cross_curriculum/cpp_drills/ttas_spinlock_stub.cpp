// ttas_spinlock_stub.cpp -- YOUR DRILL (implement, then compile & run)
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread ttas_spinlock_stub.cpp
//
// Implement a test-and-test-and-set (TTAS) spinlock. First spin on a cheap
// relaxed LOAD while the lock looks held (no coherence traffic), and only try
// the atomic exchange when it looks free. Get the memory orderings right:
// acquire on the winning exchange, release on unlock.
// Target: ~8 minutes. Firms: HRT, Jump, Optiver/IMC, Citadel Securities.
//
// Until lock()/unlock() enforce mutual exclusion, the 8 threads race on a plain
// counter and lose updates -> the assert in tests() fails.
//
// Hints:
//   lock():  for(;;){ while(locked_.load(relaxed)){} if(!locked_.exchange(true, acquire)) return; }
//   unlock(): locked_.store(false, release);

#include <atomic>
#include <cassert>
#include <cstdio>
#include <thread>
#include <vector>

namespace drill {

class TtasSpinlock {
public:
    void lock() {
        // TODO(you): test-and-test-and-set acquire (see hints in the header).
    }
    void unlock() {
        // TODO(you): release-store false.
    }
private:
    [[maybe_unused]] std::atomic<bool> locked_{false};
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
