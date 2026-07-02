// Solution -- Day 12: Print In Order (LeetCode 1114)
// Reference answer for exercises/exercise_day_12.cpp. Standalone: compile and run
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_12.cpp -o s12 -pthread && ./s12
//
// Two canonical implementations of "print firstsecondthird regardless of thread
// scheduling": a condition-variable turn variable, and one-shot promise/future.

#include <cassert>
#include <condition_variable>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>

namespace curriculum {

// Guarded recorder so appends never race; the ORDER is what we enforce.
struct OrderLog {
    std::mutex mu;
    std::string seq;
    void record(const std::string& token) {
        std::lock_guard<std::mutex> lock(mu);
        seq += token;
    }
};

// (a) condition variable + guarded turn variable.
class FooCV {
public:
    void first(const std::function<void()>& printFirst) {
        std::unique_lock<std::mutex> lock(mu_);
        printFirst();
        stage_ = 2;
        cv_.notify_all();
    }
    void second(const std::function<void()>& printSecond) {
        std::unique_lock<std::mutex> lock(mu_);
        cv_.wait(lock, [this] { return stage_ == 2; });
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
    int stage_ = 1;  // next call allowed to run; invariant 1 -> 2 -> 3
};

// (b) one-shot promise/future. The future IS the happens-before edge.
class FooPromise {
public:
    void first(const std::function<void()>& printFirst) {
        printFirst();
        p12_.set_value();          // fulfilled exactly once
    }
    void second(const std::function<void()>& printSecond) {
        f12_.get();                // consumed exactly once
        printSecond();
        p23_.set_value();
    }
    void third(const std::function<void()>& printThird) {
        f23_.get();
        printThird();
    }
private:
    std::promise<void> p12_, p23_;
    std::future<void> f12_ = p12_.get_future();
    std::future<void> f23_ = p23_.get_future();
};

template <class Foo>
std::string run_once() {
    Foo foo;
    OrderLog log;
    auto printer = [&log](const char* token) {
        return [&log, token] { log.record(token); };
    };
    // Launch in a scrambled order so ordering must come from the object.
    std::thread t3([&] { foo.third(printer("third")); });
    std::thread t1([&] { foo.first(printer("first")); });
    std::thread t2([&] { foo.second(printer("second")); });
    t3.join(); t1.join(); t2.join();
    return log.seq;
}

}  // namespace curriculum

int main() {
    using namespace curriculum;
    const std::string expected = "firstsecondthird";
    for (int t = 0; t < 500; ++t) {
        assert(run_once<FooCV>() == expected);
        assert(run_once<FooPromise>() == expected);
    }
    std::cout << "All tests passed.\n";
    return 0;
}
