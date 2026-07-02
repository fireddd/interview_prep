// Solution -- Day 13: Fizz Buzz Multithreaded (LeetCode 1195)
// Reference answer for exercises/exercise_day_13.cpp. Standalone: compile and run
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_13.cpp -o s13 -pthread && ./s13
//
// Four threads (fizz, buzz, fizzbuzz, number) share one guarded counter and a
// condition variable, using notify_all so exactly one owner proceeds per number.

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
        while (true) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return done_() || isFizz_(current_); });
            if (done_()) return;
            printFizz();
            advance_();
        }
    }
    void buzz(const std::function<void()>& printBuzz) {
        while (true) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return done_() || isBuzz_(current_); });
            if (done_()) return;
            printBuzz();
            advance_();
        }
    }
    void fizzbuzz(const std::function<void()>& printFizzBuzz) {
        while (true) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return done_() || isFizzBuzz_(current_); });
            if (done_()) return;
            printFizzBuzz();
            advance_();
        }
    }
    void number(const std::function<void(int)>& printNumber) {
        while (true) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return done_() || isNumber_(current_); });
            if (done_()) return;
            printNumber(current_);
            advance_();
        }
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
