#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Solution -- Day 3: Mutexes and RAII Locks.
Counter::increment() takes mu_ via lock_guard and applies exactly one ++, so the
read-modify-write can't interleave. concurrent_total hammers one Counter from many
threads and always returns threads*per. Standalone: prints "All tests passed."
*/


namespace curriculum {

class Counter {
public:
    void increment() {
        std::lock_guard<std::mutex> lk(mu_);  // lock; auto-unlock at scope end
        ++value_;                             // critical section (one line)
    }
    long long get() const {
        std::lock_guard<std::mutex> lk(mu_);
        return value_;
    }
private:
    mutable std::mutex mu_;
    long long value_ = 0;
};

long long concurrent_total(int threads, int per) {
    Counter c;
    std::vector<std::thread> ts;
    ts.reserve(threads);
    for (int t = 0; t < threads; ++t)
        ts.emplace_back([&c, per] { for (int i = 0; i < per; ++i) c.increment(); });
    for (auto& th : ts) th.join();
    return c.get();
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    Counter c;
    c.increment();
    c.increment();
    assert(c.get() == 2);

    assert(concurrent_total(1, 0) == 0);
    assert(concurrent_total(4, 10000) == 40000);
    assert(concurrent_total(8, 25000) == 200000);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
