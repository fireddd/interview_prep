#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Solution -- Day 2: Threading Basics.
worker_sum:  one thread writes into a captured slot; join() before the read is
             the happens-before edge, so no lock is needed.
add_via_ref: one thread per delta, each adds into a shared int (std::ref) under a
             shared mutex, since concurrent += on one int would otherwise race.
Standalone: compiles, runs, prints "All tests passed."
*/


namespace curriculum {

long long worker_sum(int n) {
    long long result = 0;
    std::thread t([&result, n] {
        long long s = 0;
        for (int i = 1; i <= n; ++i) s += i;
        result = s;                 // written before the thread ends...
    });
    t.join();                       // ...and join() makes it visible here.
    return result;
}

int add_via_ref(int start, const std::vector<int>& deltas) {
    int shared = start;
    std::mutex mu;
    std::vector<std::thread> ts;
    ts.reserve(deltas.size());
    for (int d : deltas) {
        // std::ref shares `shared` and `mu`; the lock makes each add atomic.
        ts.emplace_back([&shared, &mu, d] {
            std::lock_guard<std::mutex> lk(mu);
            shared += d;
        });
    }
    for (auto& th : ts) th.join();
    return shared;
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    assert(worker_sum(0) == 0);
    assert(worker_sum(1) == 1);
    assert(worker_sum(1000) == 500500);
    assert(worker_sum(100000) == 5000050000LL);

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
