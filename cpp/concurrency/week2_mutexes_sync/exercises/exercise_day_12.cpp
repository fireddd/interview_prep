#include <cassert>
#include <condition_variable>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>

/*
Exercise -- Day 12: Print In Order  (LeetCode 1114)
===================================================

Problem: three threads share one Foo object. One thread calls first(), one calls
second(), one calls third(); the OS may run them in ANY order. Make the program
always produce the string "firstsecondthird". Each print method is handed a
callback that records its token; your job is the SYNCHRONIZATION so the callbacks
fire in the right order.

Implement TWO versions (both are graded by tests() below):
  1. FooCV       -- a condition variable + a guarded integer "turn" variable.
  2. FooPromise  -- std::promise / std::future one-shot signalling.

Fill in every // TODO(you). Do NOT read solutions/solution_day_12.cpp until your
tests() passes. When correct, running this file prints exactly:
    All tests passed.

Quiz:
Q1: Launch order t3,t1,t2 does not determine run order. Why not, and where must
    the ordering guarantee actually live?
A1: The OS scheduler decides which ready thread runs when; spawn order says
    nothing about execution order. The guarantee must live INSIDE first/second/
    third (a turn variable or a promise), not in how threads are created.

Q2: In the cv version, why wait with a predicate -- cv_.wait(lock, pred) -- and
    not a bare cv_.wait(lock)?
A2: A condition variable may return from wait() spuriously (no notify at all).
    The predicate loop re-checks the shared turn variable and only proceeds when
    it is genuinely this thread's turn; a bare wait() could fall through early.

Q3: What are the one-shot / ownership semantics of std::future that make
    promise/future a clean sequencing tool?
A3: A future is single-consumer and single-shot: get() may be called exactly
    once (it consumes the value/void, leaving valid()==false); the matching
    promise may be fulfilled exactly once (a 2nd set_value throws future_error).
    So each promise/future models one directed happens-before edge.

Q4: In FooPromise, why must first() call set_value() only after printFirst()?
A4: set_value() is the release that unblocks second()'s get(); doing the print
    first establishes the happens-before edge so second() cannot observe a
    half-done first().
*/

namespace curriculum {

// GIVEN: a guarded recorder. No data race on the string; you control the ORDER.
struct OrderLog {
    std::mutex mu;
    std::string seq;
    void record(const std::string& token) {
        std::lock_guard<std::mutex> lock(mu);
        seq += token;
    }
};

// (1) condition variable + guarded turn variable ----------------------------
class FooCV {
public:
    void first(const std::function<void()>& printFirst) {
        // TODO(you): under mu_, run printFirst(), then set stage_=2 and
        //            notify cv_ so second() may proceed.
        (void)printFirst; (void)stage_;
    }
    void second(const std::function<void()>& printSecond) {
        // TODO(you): under mu_, wait on cv_ until stage_==2, run printSecond(),
        //            then set stage_=3 and notify cv_.
        (void)printSecond;
    }
    void third(const std::function<void()>& printThird) {
        // TODO(you): under mu_, wait on cv_ until stage_==3, run printThird().
        (void)printThird;
    }
private:
    std::mutex mu_;
    std::condition_variable cv_;
    int stage_ = 1;  // next call allowed to run; invariant 1 -> 2 -> 3
};

// (2) promise / future ------------------------------------------------------
class FooPromise {
public:
    void first(const std::function<void()>& printFirst) {
        // TODO(you): run printFirst(), then fulfill p12_ (set_value) to release
        //            second().
        (void)printFirst;
    }
    void second(const std::function<void()>& printSecond) {
        // TODO(you): block on f12_ (get) until first() fulfilled p12_, run
        //            printSecond(), then fulfill p23_.
        (void)printSecond;
    }
    void third(const std::function<void()>& printThird) {
        // TODO(you): block on f23_ (get) until second() fulfilled p23_, then run
        //            printThird().
        (void)printThird;
    }
private:
    std::promise<void> p12_, p23_;
    std::future<void> f12_ = p12_.get_future();
    std::future<void> f23_ = p23_.get_future();
};

// GIVEN: launch the three calls in a scrambled order and return the sequence.
template <class Foo>
std::string run_once() {
    Foo foo;
    OrderLog log;
    auto printer = [&log](const char* token) {
        return [&log, token] { log.record(token); };
    };
    std::thread t3([&] { foo.third(printer("third")); });
    std::thread t1([&] { foo.first(printer("first")); });
    std::thread t2([&] { foo.second(printer("second")); });
    t3.join(); t1.join(); t2.join();
    return log.seq;
}

}  // namespace curriculum

// FAILS (assertion) until both implementations are correct.
static void tests() {
    using namespace curriculum;
    const std::string expected = "firstsecondthird";
    for (int t = 0; t < 300; ++t) {
        assert(run_once<FooCV>() == expected);
        assert(run_once<FooPromise>() == expected);
    }
}

int main() {
    tests();
    std::cout << "All tests passed.\n";
    return 0;
}
