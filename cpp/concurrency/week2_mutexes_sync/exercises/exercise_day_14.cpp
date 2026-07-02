// Exercise -- Day 14: Print Zero Even Odd (LeetCode 1116)
// Implement the coordination in BOTH classes so the strict sequence
// 0 1 0 2 0 3 ... 0 n is produced. Study content/day_14_zero_even_odd.cpp first,
// then implement from memory. Reference: solutions/solution_day_14.cpp.
//   clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_14.cpp -o e14 -pthread && ./e14
//
// Problem: three threads share a zero() / odd() / even() protocol. zero() must
// print 0 before every number; odd() prints the odd numbers, even() the even
// ones, always right after a 0. You implement it two ways:
//   (1) ZeroEvenOddCV  -- a condition_variable + a `turn_` state machine.
//   (2) ZeroEvenOddSem -- one binary_semaphore per thread, zero as pacemaker.
//
// The method bodies below do nothing, so run_concurrent returns an empty log and
// tests() FAILS until you implement the coordination in both classes.
//
// Quiz:
// Q1: Why does zero() decide the next turn (ODD vs EVEN) instead of odd()/even()
//     racing to claim it?
// A1: A single owner of the transition removes the race: zero() knows num_'s
//     parity, so it hands the turn to exactly the right thread. If odd and even
//     both woke and self-selected, both could proceed or neither would.
// Q2: In the semaphore version, why start zeroSem_ at 1 and the others at 0?
// A2: The permit counts encode "who may run now." Exactly one permit exists and
//     it starts with zero(), so zero() runs first; it then releases into odd or
//     even, which release back to zero. The single travelling permit enforces
//     the strict 0,x,0,x alternation with no shared counter to guard.
// Q3: Why must odd()/even() also wake on `num_ > n_`, not only on their turn?
// A3: Otherwise, after the last number is printed those threads block on a turn
//     that never comes and never join -- a shutdown deadlock. The num_ > n_
//     escape lets them wake and return.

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
        // TODO(you): for k in 0..n_-1: wait until turn_ == ZERO; printNumber(0);
        // set turn_ to ODD or EVEN based on num_'s parity; notify_all.
        (void)printNumber; (void)n_; (void)num_; (void)turn_;
    }
    void odd(const std::function<void(int)>& printNumber) {
        // TODO(you): loop: wait until turn_ == ODD || num_ > n_; if num_ > n_
        // return; printNumber(num_); ++num_; turn_ = ZERO; notify_all.
        (void)printNumber;
    }
    void even(const std::function<void(int)>& printNumber) {
        // TODO(you): same shape as odd(), gated on turn_ == EVEN.
        (void)printNumber;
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
        // TODO(you): for i in 1..n_: acquire zeroSem_; printNumber(0); release
        // oddSem_ if i is odd else evenSem_.
        (void)printNumber; (void)n_;
    }
    void odd(const std::function<void(int)>& printNumber) {
        // TODO(you): for i = 1,3,5..<=n_: acquire oddSem_; printNumber(i);
        // release zeroSem_.
        (void)printNumber;
    }
    void even(const std::function<void(int)>& printNumber) {
        // TODO(you): for i = 2,4,6..<=n_: acquire evenSem_; printNumber(i);
        // release zeroSem_.
        (void)printNumber;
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
