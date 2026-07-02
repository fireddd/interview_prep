// Solution -- Day 14: Print Zero Even Odd (LeetCode 1116)
// Reference answer for exercises/exercise_day_14.cpp. Standalone: compile and run
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_14.cpp -o s14 -pthread && ./s14
//
// Strict 0 1 0 2 0 3 ... alternation, done two ways: a condition-variable state
// machine and one binary_semaphore per thread (zero as pacemaker).

#include <cassert>
#include <condition_variable>
#include <functional>
#include <iostream>
#include <mutex>
#include <semaphore>
#include <thread>
#include <vector>

namespace curriculum {

struct IntLog {
    std::mutex mu;
    std::vector<int> seq;
    void push(int v) {
        std::lock_guard<std::mutex> lock(mu);
        seq.push_back(v);
    }
};

// (1) condition-variable state machine.
class ZeroEvenOddCV {
public:
    explicit ZeroEvenOddCV(int n) : n_(n) {}

    void zero(const std::function<void(int)>& printNumber) {
        for (int k = 0; k < n_; ++k) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return turn_ == ZERO; });
            printNumber(0);
            turn_ = (num_ % 2 == 1) ? ODD : EVEN;
            cv_.notify_all();
        }
    }
    void odd(const std::function<void(int)>& printNumber) {
        while (true) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return turn_ == ODD || num_ > n_; });
            if (num_ > n_) return;
            printNumber(num_);
            ++num_;
            turn_ = ZERO;
            cv_.notify_all();
        }
    }
    void even(const std::function<void(int)>& printNumber) {
        while (true) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return turn_ == EVEN || num_ > n_; });
            if (num_ > n_) return;
            printNumber(num_);
            ++num_;
            turn_ = ZERO;
            cv_.notify_all();
        }
    }

private:
    enum Turn { ZERO, ODD, EVEN };
    const int n_;
    int num_ = 1;
    Turn turn_ = ZERO;
    std::mutex mu_;
    std::condition_variable cv_;
};

// (2) one binary_semaphore per thread.
class ZeroEvenOddSem {
public:
    explicit ZeroEvenOddSem(int n) : n_(n) {}

    void zero(const std::function<void(int)>& printNumber) {
        for (int i = 1; i <= n_; ++i) {
            zeroSem_.acquire();
            printNumber(0);
            if (i % 2 == 1) oddSem_.release();
            else            evenSem_.release();
        }
    }
    void odd(const std::function<void(int)>& printNumber) {
        for (int i = 1; i <= n_; i += 2) {
            oddSem_.acquire();
            printNumber(i);
            zeroSem_.release();
        }
    }
    void even(const std::function<void(int)>& printNumber) {
        for (int i = 2; i <= n_; i += 2) {
            evenSem_.acquire();
            printNumber(i);
            zeroSem_.release();
        }
    }

private:
    const int n_;
    std::binary_semaphore zeroSem_{1}, oddSem_{0}, evenSem_{0};
};

std::vector<int> reference_sequence(int n) {
    std::vector<int> out;
    for (int i = 1; i <= n; ++i) { out.push_back(0); out.push_back(i); }
    return out;
}

template <class Impl>
std::vector<int> run_concurrent(int n) {
    Impl obj(n);
    IntLog log;
    auto sink = [&log](int v) { log.push(v); };
    std::thread tz([&] { obj.zero(sink); });
    std::thread to([&] { obj.odd(sink); });
    std::thread te([&] { obj.even(sink); });
    tz.join(); to.join(); te.join();
    return log.seq;
}

}  // namespace curriculum

int main() {
    using namespace curriculum;
    for (int n : {1, 2, 5, 50}) {
        auto expected = reference_sequence(n);
        for (int t = 0; t < 100; ++t) {
            assert((run_concurrent<ZeroEvenOddCV>(n) == expected));
            assert((run_concurrent<ZeroEvenOddSem>(n) == expected));
        }
    }
    std::cout << "All tests passed.\n";
    return 0;
}
