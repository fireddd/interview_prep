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
Exercise -- Day 34: Async Composition (Continuations, Timeouts, Cancellation)
=============================================================================

Problem: implement three composition helpers and make the assertions in tests()
pass. Do NOT peek at solutions/solution_day_34.cpp until you have tried.

  1. then_value(f, g): the simplest continuation -- run f() to get a value, then
     feed it to g and return g's result. (No pool needed; this is the pure
     data-flow shape of a continuation: g runs only after f's value exists.)

  2. wait_with_timeout(fut, budget_ms): wait at most budget_ms milliseconds for
     the future. Return true if the value became ready in time, false on
     timeout. Do not call .get() -- that would block past the budget.

  3. cancellable_sum(token, values): sum 'values', but check token every step
     and stop early (returning the partial sum so far) if stop was requested.

Quiz (answer before you code):
  Q1: std::future has no .then(). Name one way to implement continuations.
  A1: Schedule a task (e.g. on a thread pool) that blocks on the input future's
      .get(), applies f, and stores the result into a new promise/future.

  Q2: future.wait_for returns three statuses. What are they?
  A2: ready (value available), timeout (budget elapsed first), deferred (a lazy
      std::async task not yet started -- runs only when you .get() it).

  Q3: Why can't you forcibly kill a slow thread in standard C++?
  A3: There is no std::thread::kill. A thread killed mid-op could hold a locked
      mutex forever, corrupt half-updated state, or leak resources. Cancellation
      must be cooperative: the worker polls a stop flag and unwinds cleanly.

  Q4: After wait_for returns timeout, is the background work still running?
  A4: Yes. The future stays valid and the task keeps consuming resources; you
      must still reap it (or cancel it) -- a timeout only stops YOU from waiting.
*/


namespace curriculum {

// 1. Run f, then feed its result to g. Return g's result.
template <class F, class G>
auto then_value(F f, G g) -> decltype(g(f())) {
    // TODO(you): call f(), pass the value to g, return g's result.
    (void)f;
    return g(0);  // wrong: ignores f() entirely
}

// 2. Wait at most budget_ms for fut. Return true iff it became ready in time.
template <class T>
bool wait_with_timeout(std::future<T>& fut, int budget_ms) {
    // TODO(you): use fut.wait_for(...) and compare against std::future_status::ready.
    (void)fut;
    (void)budget_ms;
    return true;  // wrong sentinel: claims ready even when it timed out
}

// 3. Sum values, but stop early (return the partial sum) if stop is requested.
long long cancellable_sum(std::stop_token token, const std::vector<long long>& values) {
    // TODO(you): loop over values, break if token.stop_requested(), accumulate.
    (void)token;
    (void)values;
    return -1;  // wrong sentinel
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
