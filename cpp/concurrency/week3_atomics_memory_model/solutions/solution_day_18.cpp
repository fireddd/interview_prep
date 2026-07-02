#include <atomic>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Solution - Day 18: Thread-Safe Singleton
========================================

Reference implementation of exercise_day_18.cpp.

Registry::instance() is a correct thread-safe lazy singleton. This solution uses
double-checked locking built on std::atomic<Registry*>:

    - Fast path: an ACQUIRE load of ptr_. No lock once initialized.
    - Slow path (only until initialized): take the mutex, RE-CHECK ptr_ under the
      lock (another thread may have set it between our load and the lock),
      construct the object, then RELEASE-store the pointer.

The happens-before edge: the release store on ptr_ synchronizes-with the acquire
load that observes it, so a thread that sees a non-null ptr_ also sees the fully
constructed Registry -- never a half-built one.

(An equally correct alternative is std::call_once + std::once_flag; shown in a
comment at the bottom.)

Build & run:
    clang++ -std=c++20 -Wall -Wextra -O2 solution_day_18.cpp -o /tmp/sol18 -pthread
    ./ /tmp/sol18   ->  prints "All tests passed."
*/


namespace curriculum {

class Registry {
public:
    static std::atomic<int> ctor_calls;

    Registry() {
        for (volatile int spin = 0; spin < 1'000'000; ) { spin = spin + 1; }
        value_ = 7;
        ctor_calls.fetch_add(1, std::memory_order_relaxed);
    }

    int value() const { return value_; }

    static Registry& instance() {
        // Fast path: acquire pairs with the release store below.
        Registry* p = ptr_.load(std::memory_order_acquire);
        if (p == nullptr) {                              // maybe first call
            std::scoped_lock lock(mu_);                  // serialize initializers
            p = ptr_.load(std::memory_order_relaxed);    // re-check under lock
            if (p == nullptr) {                          // still first call
                p = new Registry();                      // construct fully...
                ptr_.store(p, std::memory_order_release);// ...then publish
            }
        }
        return *p;
    }

private:
    int value_ = 0;
    static std::atomic<Registry*> ptr_;
    static std::mutex mu_;
};

std::atomic<int> Registry::ctor_calls{0};
std::atomic<Registry*> Registry::ptr_{nullptr};
std::mutex Registry::mu_;

// --- Alternative correct implementation (call_once), for reference ------------
// class Registry {
//     ...
//     static Registry& instance() {
//         std::call_once(flag_, [] { ptr_ = new Registry(); });
//         return *ptr_;
//     }
//     static std::once_flag flag_;
//     static Registry* ptr_;
// };
// std::once_flag Registry::flag_;
// Registry* Registry::ptr_ = nullptr;

}  // namespace curriculum


static void tests() {
    using curriculum::Registry;
    Registry::ctor_calls.store(0, std::memory_order_relaxed);

    constexpr int kThreads = 32;
    std::vector<Registry*> seen(kThreads, nullptr);
    std::vector<std::thread> ts;
    ts.reserve(kThreads);
    for (int i = 0; i < kThreads; ++i) {
        ts.emplace_back([i, &seen] {
            Registry& r = Registry::instance();
            seen[static_cast<std::size_t>(i)] = &r;
        });
    }
    for (auto& t : ts) t.join();

    // 1) Every thread saw the SAME instance.
    for (int i = 0; i < kThreads; ++i) {
        assert(seen[static_cast<std::size_t>(i)] != nullptr);
        assert(seen[static_cast<std::size_t>(i)] == seen[0]);
    }
    // 2) The constructor ran EXACTLY ONCE.
    assert(Registry::ctor_calls.load() == 1);
    // 3) The instance is fully constructed (value published, not garbage/zero).
    assert(seen[0]->value() == 7);

    // 4) A later call still returns the same instance, no new construction.
    Registry& again = Registry::instance();
    assert(&again == seen[0]);
    assert(Registry::ctor_calls.load() == 1);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
