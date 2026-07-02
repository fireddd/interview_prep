// Exercise -- Day 13: Fizz Buzz Multithreaded (LeetCode 1195)
// Implement the four coordination methods below so the asserts pass. Study
// content/day_13_fizzbuzz_multithreaded.cpp first, then implement from memory.
// Reference answer: solutions/solution_day_13.cpp (open it only after you try).
//   clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_13.cpp -o e13 -pthread && ./e13
//
// Problem: four threads run concurrently -- fizz, buzz, fizzbuzz, number. For
// each i in 1..n exactly one of them must "print" its token, in order, so the
// interleaving is always the FizzBuzz sequence. Coordinate them with the shared
// guarded counter current_ and the condition_variable already declared for you.
//
// Fill in fizz/buzz/fizzbuzz/number. As given they do nothing, so run_concurrent
// returns an empty log and tests() FAILS until you implement the coordination.
//
// Quiz:
// Q1: Why must the wait predicate be `done_() || isFizz_(current_)` and not just
//     `isFizz_(current_)`?
// A1: Without the done_() escape, the fizz thread blocks forever once current_
//     passes n (its predicate never becomes true again) and never joins -- a
//     deadlock at shutdown. done_() lets every waiter wake and return.
// Q2: Why notify_ALL after advancing, not notify_one?
// A2: Only one specific thread owns the next value, but you don't know which.
//     notify_one might wake the wrong waiter, which re-checks its predicate and
//     goes back to sleep -- a lost wakeup / stall. notify_all wakes everyone;
//     each re-tests its predicate and exactly the owner proceeds.
// Q3: Why re-check the predicate in a loop (via cv_.wait's predicate form)
//     rather than a bare cv_.wait()?
// A3: To handle spurious wakeups and the notify_all fan-out: a thread may wake
//     when it is not its turn, so it must re-test the condition and keep waiting.

#include <cassert>
#include <condition_variable>
#include <functional>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace curriculum {

struct TokenLog {
    std::mutex mu;
    std::vector<std::string> tokens;
    void push(const std::string& t) {
        std::lock_guard<std::mutex> lock(mu);
        tokens.push_back(t);
    }
};

class FizzBuzz {
public:
    explicit FizzBuzz(int n) : n_(n) {}

    void fizz(const std::function<void()>& printFizz) {
        // TODO(you): loop -- take the lock, wait until done_() || isFizz_(current_);
        // if done_() return; else printFizz(); advance_().
        (void)printFizz;
    }
    void buzz(const std::function<void()>& printBuzz) {
        // TODO(you): same shape, gated on isBuzz_(current_).
        (void)printBuzz;
    }
    void fizzbuzz(const std::function<void()>& printFizzBuzz) {
        // TODO(you): same shape, gated on isFizzBuzz_(current_).
        (void)printFizzBuzz;
    }
    void number(const std::function<void(int)>& printNumber) {
        // TODO(you): same shape, gated on isNumber_(current_); call
        // printNumber(current_) before advancing.
        (void)printNumber;
    }

private:
    bool done_() const { return current_ > n_; }
    static bool isFizzBuzz_(int v) { return v % 15 == 0; }
    static bool isFizz_(int v)     { return v % 3 == 0 && v % 5 != 0; }
    static bool isBuzz_(int v)     { return v % 5 == 0 && v % 3 != 0; }
    static bool isNumber_(int v)   { return v % 3 != 0 && v % 5 != 0; }
    void advance_() { ++current_; cv_.notify_all(); }

    const int n_;
    int current_ = 1;
    std::mutex mu_;
    std::condition_variable cv_;
};

std::vector<std::string> reference_sequence(int n) {
    std::vector<std::string> out;
    for (int i = 1; i <= n; ++i) {
        if (i % 15 == 0)      out.push_back("fizzbuzz");
        else if (i % 3 == 0)  out.push_back("fizz");
        else if (i % 5 == 0)  out.push_back("buzz");
        else                  out.push_back(std::to_string(i));
    }
    return out;
}

std::vector<std::string> run_concurrent(int n) {
    FizzBuzz fb(n);
    TokenLog log;
    std::thread tf([&] { fb.fizz([&]      { log.push("fizz"); }); });
    std::thread tb([&] { fb.buzz([&]      { log.push("buzz"); }); });
    std::thread tfb([&]{ fb.fizzbuzz([&]  { log.push("fizzbuzz"); }); });
    std::thread tn([&] { fb.number([&](int v){ log.push(std::to_string(v)); }); });
    tf.join(); tb.join(); tfb.join(); tn.join();
    return log.tokens;
}

}  // namespace curriculum

int main() {
    using namespace curriculum;
    for (int n : {15, 30, 100}) {
        auto expected = reference_sequence(n);
        for (int t = 0; t < 100; ++t) {
            assert(run_concurrent(n) == expected);
        }
    }
    std::cout << "All tests passed.\n";
    return 0;
}
