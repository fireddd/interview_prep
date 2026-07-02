#include <cassert>
#include <cstdio>
#include <exception>
#include <future>
#include <numeric>
#include <stdexcept>
#include <thread>
#include <vector>

/*
Solution -- Day 27: Futures, Promises, and shared_future
========================================================

Reference implementation for exercise_day_27.cpp. All threads are joined; the
exception rides the future's shared state and is rethrown at get(); the
shared_future is copied to each reader. Tests are identical to the exercise.
*/


namespace curriculum {

// Set `value` into a promise on another thread; return the future's get().
inline int produce_via_promise(int value) {
    std::promise<int> prom;
    std::future<int> fut = prom.get_future();
    std::thread producer([p = std::move(prom), value]() mutable {
        p.set_value(value);            // publish; happens-before the get() below
    });
    int result = fut.get();            // blocks until set_value runs
    producer.join();
    return result;
}

// Run a throwing task on another thread, route the exception through the future,
// and return whether the consumer's get() rethrew.
inline bool capture_exception_through_future() {
    std::promise<int> prom;
    std::future<int> fut = prom.get_future();
    std::thread producer([p = std::move(prom)]() mutable {
        try {
            throw std::runtime_error("worker failed");
        } catch (...) {
            p.set_exception(std::current_exception());  // store the error
        }
    });
    bool threw = false;
    try {
        (void)fut.get();               // rethrows the runtime_error here
    } catch (const std::exception&) {
        threw = true;
    }
    producer.join();
    return threw;
}

// Broadcast `value` to `readers` threads via one shared_future; sum observations.
inline long broadcast_sum(int value, int readers) {
    std::promise<int> prom;
    std::shared_future<int> shared = prom.get_future().share();

    std::vector<int> observed(static_cast<std::size_t>(readers), -1);
    std::vector<std::thread> ts;
    for (int i = 0; i < readers; ++i) {
        ts.emplace_back([sf = shared, i, &observed] {
            observed[static_cast<std::size_t>(i)] = sf.get();  // all read same val
        });
    }
    prom.set_value(value);             // unblocks every reader's get()
    for (auto& t : ts) t.join();
    return std::accumulate(observed.begin(), observed.end(), 0L);
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) Value handoff across a thread.
    assert(produce_via_promise(5050) == 5050);
    assert(produce_via_promise(-7) == -7);

    // 2) An exception thrown in a worker must resurface at get().
    assert(capture_exception_through_future() == true);

    // 3) shared_future fan-out: every reader sees the same value.
    assert(broadcast_sum(7, 6) == 42);
    assert(broadcast_sum(3, 10) == 30);
    assert(broadcast_sum(0, 4) == 0);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
