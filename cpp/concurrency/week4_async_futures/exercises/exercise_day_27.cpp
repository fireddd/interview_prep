#include <cassert>
#include <cstdio>
#include <future>
#include <numeric>
#include <stdexcept>
#include <thread>
#include <vector>

/*
Exercise -- Day 27: Futures, Promises, and shared_future
========================================================

Problem:
    Implement three small functions that exercise the future/promise machinery.

    1. produce_via_promise(int value): run a producer on a SEPARATE std::thread
       that sets `value` into a std::promise; return what the connected future's
       get() yields. (Join the thread; do not leak it.)

    2. capture_exception_through_future(): run a task that THROWS on another
       thread, route the exception through the future, and return true iff the
       consumer's get() rethrew (caught here). Return false if no exception
       surfaced.

    3. broadcast_sum(int value, int readers): create ONE shared_future carrying
       `value`, have `readers` threads each call get() on their own copy, and
       return the SUM of everything the readers observed (should be value*readers).

Quiz:
Q1: Why is std::future move-only and its get() single-shot?
A1: get() MOVES the value out of the shared state, so there is nothing left to
    return a second time; a second get() is undefined behavior. Move-only
    ownership makes that single-consumer contract explicit.

Q2: How does an exception thrown in a worker reach the waiting thread?
A2: It is stored in the shared state (via promise.set_exception, or by letting a
    packaged_task/async task throw). The consumer's future.get() RETHROWS it on
    the consumer thread, so a try/catch around get() sees it.

Q3: What does wait_for return, and why is that useful?
A3: A std::future_status: ready, timeout, or deferred. It lets you wait with a
    deadline (a latency budget) instead of blocking indefinitely.

Q4: Why can many threads safely call get() on copies of the same shared_future?
A4: shared_future is copyable and its get() is repeatable and read-only against a
    value published exactly once; the set-value happens-before every get(), so
    there is no data race among the readers.
*/


namespace curriculum {

// TODO(you): set `value` into a promise on ANOTHER thread; return future.get().
inline int produce_via_promise(int value) {
    (void)value;
    return -1;  // wrong sentinel: replace with a promise/future handoff.
}

// TODO(you): make a task throw, route it through a future, and return whether
// the consumer's get() rethrew.
inline bool capture_exception_through_future() {
    return false;  // wrong: replace so a real thrown exception is observed.
}

// TODO(you): broadcast `value` to `readers` threads via a single shared_future
// and return the sum of what they each observed (expected value*readers).
inline long broadcast_sum(int value, int readers) {
    (void)value;
    (void)readers;
    return -1;  // wrong sentinel: replace with a shared_future fan-out.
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
