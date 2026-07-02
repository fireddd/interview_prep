#include <atomic>
#include <cassert>
#include <chrono>
#include <cstdio>
#include <functional>
#include <future>
#include <stop_token>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Solution -- Day 34: Async Composition (Continuations, Timeouts, Cancellation)
=============================================================================
Reference implementation for exercise_day_34.cpp. Same tests(), correctly
implemented. Prints "All tests passed." when the assertions hold.
*/


namespace curriculum {

// 1. Run f, then feed its result to g. This is the pure continuation shape:
//    g runs only after f() has produced a value.
template <class F, class G>
auto then_value(F f, G g) -> decltype(g(f())) {
    return g(f());
}

// 2. Wait at most budget_ms for fut. wait_for returns a std::future_status;
//    only `ready` means the value is available. We deliberately do NOT call
//    .get(), which would block past the budget.
template <class T>
bool wait_with_timeout(std::future<T>& fut, int budget_ms) {
    return fut.wait_for(std::chrono::milliseconds(budget_ms)) ==
           std::future_status::ready;
}

// 3. Sum values, checking the stop_token each step. On a stop request we break
//    and return the partial sum accumulated so far -- a cooperative unwind.
long long cancellable_sum(std::stop_token token, const std::vector<long long>& values) {
    long long sum = 0;
    for (long long v : values) {
        if (token.stop_requested()) break;
        sum += v;
    }
    return sum;
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1. Continuation: load a number, then square it -> (7*7)=49.
    {
        int r = then_value([] { return 7; }, [](int x) { return x * x; });
        assert(r == 49);

        // Chain three stages: 3 -> +10 -> *2 = 26.
        int chained = then_value(
            [] { return then_value([] { return 3; }, [](int x) { return x + 10; }); },
            [](int y) { return y * 2; });
        assert(chained == 26);
    }

    // 2a. A fast task must be reported ready within a generous budget.
    {
        std::future<int> fast = std::async(std::launch::async, [] {
            std::this_thread::sleep_for(10ms);
            return 5;
        });
        bool ready = wait_with_timeout(fast, 500);
        assert(ready);
        assert(fast.get() == 5);
    }

    // 2b. A slow task must be reported NOT ready within a tiny budget.
    {
        std::future<int> slow = std::async(std::launch::async, [] {
            std::this_thread::sleep_for(300ms);
            return 9;
        });
        bool ready = wait_with_timeout(slow, 10);
        assert(!ready);
        slow.get();  // reap the background task so its thread joins cleanly
    }

    // 3a. No cancellation: full sum of 1..5 = 15.
    {
        std::stop_source src;  // never signalled
        long long s = cancellable_sum(src.get_token(), {1, 2, 3, 4, 5});
        assert(s == 15);
    }

    // 3b. Pre-cancelled token: must stop before summing anything -> 0.
    {
        std::stop_source src;
        src.request_stop();  // already requested before we start
        long long s = cancellable_sum(src.get_token(), {1, 2, 3, 4, 5});
        assert(s == 0);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
