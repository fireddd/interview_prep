#include <cassert>
#include <condition_variable>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <semaphore>
#include <string>
#include <thread>

/*
Day 12: Print In Order  (LeetCode 1114)
=======================================

The problem, verbatim from LeetCode 1114 ("Print in Order"): the same instance
of a class is given to three threads. Thread A calls first(), thread B calls
second(), thread C calls third(). The threads may be scheduled in ANY order, but
your code must guarantee the program prints "firstsecondthird" -- i.e. second()
never runs before first() finishes, and third() never runs before second()
finishes. You do not control which thread the OS runs when; you only control the
synchronization inside first/second/third.

This is the simplest "thread coordination" LeetCode problem, and it is a favorite
warm-up at Optiver, IMC and Jump Trading because it forces you to say out loud
how one thread *waits for* an event produced by another. There are two canonical
answers, and a strong candidate shows both:

  (a) Condition variable + a guarded "turn" variable. We keep an int `stage_`
      that means "the next call allowed to run". first() runs immediately, bumps
      stage_ to 2, and wakes waiters. second() sleeps on the condition variable
      until stage_ == 2, runs, bumps to 3. third() waits for stage_ == 3. The
      shared datum is `stage_`; its invariant is "monotonically 1 -> 2 -> 3"; the
      mutex protects it and the condition variable is how a waiter sleeps without
      burning CPU. We ALWAYS wait in a predicate loop (cv.wait(lock, pred)) to
      absorb spurious wakeups -- a wait() can return with no notify at all.

  (b) std::promise / std::future. A promise is a one-shot, write-once mailbox; a
      future is the read-once handle to that mailbox. first() fulfills promise
      p12 (set_value); second() blocks on future f12 until it is fulfilled, then
      fulfills p23; third() blocks on f23. No mutex, no turn variable -- the
      future IS the happens-before edge. This is the "sequence concurrent actions
      without a shared lock" pattern Jump Trading probes.

One-shot ownership semantics of std::future (interviewers WILL ask): a future is
a single-consumer, single-shot handle. You may call get() exactly once; it moves
the value/void out and leaves the future empty (valid() == false). The matching
promise may be fulfilled exactly once; a second set_value throws
std::future_error. That "exactly once each way" is why promise/future models a
one-time signal so cleanly -- and why you build a NEW promise/future for every
run (they are not reusable, only movable).

What you will be able to do after this lesson:
    - Force an ordering between threads with a cv + guarded turn variable.
    - Do the same with promise/future and explain the happens-before edge.
    - State the one-shot, single-consumer semantics of std::future precisely.
    - Explain why a bare (unsynchronized) launch does NOT guarantee order.

Interview checkpoints:
    - "Implement PrintInOrder once with condition variables, once with
       promise/future." (Optiver/IMC)
    - "How do futures let you sequence actions without a shared mutex? What are
       the ownership and one-shot semantics of std::future?" (Jump Trading)
*/

namespace curriculum {

// A sink that records which call ran, in the order it ran, guarded so there is
// no data race on the shared string (the ORDER is what the lesson controls).
struct OrderLog {
    std::mutex mu;
    std::string seq;
    void record(const std::string& token) {
        std::lock_guard<std::mutex> lock(mu);
        seq += token;
    }
};

// (a) Condition variable + guarded turn variable ----------------------------
class FooCV {
public:
    void first(const std::function<void()>& printFirst) {
        std::unique_lock<std::mutex> lock(mu_);
        printFirst();          // no wait: first() is always allowed to go
        stage_ = 2;            // publish "second may now run"
        cv_.notify_all();      // wake whoever is waiting on the predicate
    }
    void second(const std::function<void()>& printSecond) {
        std::unique_lock<std::mutex> lock(mu_);
        cv_.wait(lock, [this] { return stage_ == 2; });  // predicate loop
        printSecond();
        stage_ = 3;
        cv_.notify_all();
    }
    void third(const std::function<void()>& printThird) {
        std::unique_lock<std::mutex> lock(mu_);
        cv_.wait(lock, [this] { return stage_ == 3; });
        printThird();
    }
private:
    std::mutex mu_;
    std::condition_variable cv_;
    int stage_ = 1;  // the next call permitted to run; invariant 1 -> 2 -> 3
};

// (b) promise / future ------------------------------------------------------
class FooPromise {
public:
    void first(const std::function<void()>& printFirst) {
        printFirst();
        p12_.set_value();      // fulfill the one-shot signal to second()
    }
    void second(const std::function<void()>& printSecond) {
        f12_.get();            // block until first() fulfilled p12_; consumes it
        printSecond();
        p23_.set_value();
    }
    void third(const std::function<void()>& printThird) {
        f23_.get();            // exactly-once read; after this f23_.valid()==false
        printThird();
    }
private:
    std::promise<void> p12_, p23_;
    // Grab the read handles once, at construction; a future is single-consumer.
    std::future<void> f12_ = p12_.get_future();
    std::future<void> f23_ = p23_.get_future();
};

// (c) binary_semaphore -- the leanest signal (bonus, lower latency) ----------
class FooSemaphore {
public:
    void first(const std::function<void()>& printFirst) {
        printFirst();
        s12_.release();        // raise permit: second() may proceed
    }
    void second(const std::function<void()>& printSecond) {
        s12_.acquire();        // block until first() released the permit
        printSecond();
        s23_.release();
    }
    void third(const std::function<void()>& printThird) {
        s23_.acquire();
        printThird();
    }
private:
    std::binary_semaphore s12_{0}, s23_{0};  // both start "taken"
};

// Launch the three calls in a DELIBERATELY scrambled order (third, first,
// second) so the ordering must come from the object, not the launch order.
// Returns the produced sequence for the caller to check.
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
    t3.join();
    t1.join();
    t2.join();
    return log.seq;
}

template <class Foo>
void demo_ordering(const char* name) {
    constexpr int kTrials = 500;
    const std::string expected = "firstsecondthird";
    for (int t = 0; t < kTrials; ++t) {
        std::string got = run_once<Foo>();
        if (got != expected) {
            std::cout << "  " << name << ": FAIL on trial " << t << " got \""
                      << got << "\"\n";
            return;
        }
    }
    std::cout << "  " << name << ": " << kTrials << "/" << kTrials
              << " trials produced exactly \"" << expected << "\" -> OK\n";
    assert(run_once<Foo>() == expected);
}

// Show the failure first: synchronize the string (no data race) but impose NO
// ordering. The sequence is now a coin flip -- proof that order is not free.
void demo_no_coordination() {
    std::cout << "Demo 0: no coordination -> order is NOT guaranteed\n";
    constexpr int kTrials = 500;
    const std::string expected = "firstsecondthird";
    int wrong = 0;
    for (int t = 0; t < kTrials; ++t) {
        OrderLog log;
        auto printer = [&log](const char* token) {
            return [&log, token] { log.record(token); };
        };
        std::thread t3([&] { printer("third")(); });
        std::thread t1([&] { printer("first")(); });
        std::thread t2([&] { printer("second")(); });
        t3.join(); t1.join(); t2.join();
        if (log.seq != expected) ++wrong;
    }
    std::cout << "  " << wrong << "/" << kTrials
              << " trials came out in the WRONG order (varies per run)\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 12: Print In Order (LeetCode 1114)\n";
    std::cout << std::string(72, '=') << "\n";

    curriculum::demo_no_coordination();
    std::cout << "\nDemo 1: condition variable + guarded turn variable\n";
    curriculum::demo_ordering<curriculum::FooCV>("cv");
    std::cout << "\nDemo 2: std::promise / std::future (one-shot signal)\n";
    curriculum::demo_ordering<curriculum::FooPromise>("promise/future");
    std::cout << "\nDemo 3: std::binary_semaphore (leanest signal)\n";
    curriculum::demo_ordering<curriculum::FooSemaphore>("binary_semaphore");

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Launch order != run order. Ordering must be enforced INSIDE the\n"
        "     shared object, never assumed from how threads were spawned.\n"
        "  2. cv approach: a guarded turn variable (stage_ 1->2->3) + wait on a\n"
        "     PREDICATE. Predicate loop absorbs spurious wakeups; the mutex\n"
        "     protects the turn variable; notify wakes the sleeping waiter.\n"
        "  3. promise/future approach: the future is the happens-before edge. No\n"
        "     mutex or turn variable -- fulfilling the promise releases the waiter.\n"
        "  4. std::future is single-consumer and one-shot: get() exactly once,\n"
        "     set_value() exactly once. Build a fresh promise/future per run.\n"
        "  5. binary_semaphore is the lowest-overhead one-bit signal for strict\n"
        "     hand-off between two threads.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — signalling ordered handoff
//   between threads via wait/notify on a shared state
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - cppreference: std::atomic — a lighter-weight way to sequence stages
//   using an atomic step counter and memory ordering
//   https://en.cppreference.com/w/cpp/atomic/atomic
// - Rainer Grimm (Modernes C++): "Condition Variables" — the
//   wait-for-a-condition idiom that enforces execution order
//   https://www.modernescpp.com/index.php/condition-variables/
// =============================================================================
