#include <cassert>
#include <condition_variable>
#include <functional>
#include <iostream>
#include <mutex>
#include <semaphore>
#include <string>
#include <thread>
#include <vector>

/*
Day 14: Print Zero Even Odd  (LeetCode 1116)
============================================

The problem, from LeetCode 1116 ("Print Zero Even Odd"): three threads share one
object built with an integer n. One thread runs zero(), one runs even(), one runs
odd(). Their combined output must be the interleaving

    0 1 0 2 0 3 0 4 0 5 ...   (for n = 5:  0102030405)

Rules: zero() prints "0" before every number and is called exactly n times;
odd() prints the odd numbers 1, 3, 5, ...; even() prints the even numbers
2, 4, 6, .... So a "0" always precedes each number, and odd/even alternate. This
is a strict three-way alternation, and Akuna and Quantbox use it to test whether
you can pick the RIGHT coordination primitive, not just any working one.

We build it two ways.

(1) Condition-variable state machine. One shared enum `turn_` in {ZERO, ODD,
    EVEN} says whose move it is, plus a shared counter `num_` (the next number to
    print). zero() waits for turn_ == ZERO, prints 0, then sets turn_ to ODD or
    EVEN depending on the parity of num_, and notifies. odd()/even() wait for
    their turn, print num_, increment it, hand turn_ back to ZERO. The mutex
    protects {turn_, num_}; the invariant is "turn_ names exactly one runnable
    thread." This is the most general pattern: it scales to arbitrary predicates.

(2) Semaphores. A semaphore is a counter with atomic acquire (wait for a permit,
    decrement) and release (add a permit, possibly waking a waiter). Here the
    handshake is pure signalling with no shared predicate to re-check, so
    semaphores are the leaner, lower-latency tool: no mutex, no condition, no
    predicate loop -- each thread simply blocks on its own permit. Note the
    routing constraint that answers the classic follow-up: to wake exactly ONE of
    three threads you need one permit CHANNEL per waiter, so the clean semaphore
    solution uses one binary_semaphore per thread (zeroSem, oddSem, evenSem).
    Two channels cannot address three distinct sleepers; that routing is exactly
    what the cv version buys instead with a shared `turn_` predicate. zero is the
    pacemaker: it acquires its own permit, prints 0, then releases odd's OR even's
    permit by parity; each number thread releases zero's permit back when done.

When is the semaphore version simpler / lower-latency (the Quantbox question)?
When the coordination is a fixed hand-off with no data-dependent predicate to
evaluate under a lock -- exactly this alternation. The semaphore path avoids
taking a mutex and re-checking a predicate on every step; a release/acquire pair
is a single kernel-assisted signal. The cv version is preferable when waking
conditions are complex or many threads share one predicate.

What you will be able to do after this lesson:
    - Model strict N-way alternation as a cv state machine (turn_ + num_).
    - Implement the same alternation with one binary_semaphore per thread.
    - Explain why routing a wake to 1-of-3 needs 3 channels, not 2.
    - Argue when a semaphore is simpler and lower-latency than a cv.

Interview checkpoints:
    - "Implement Zero-Even-Odd as a condition-variable state machine. Could you
       do it with binary_semaphores instead?" (Akuna Capital)
    - "Compare counting_semaphore and a condition variable for deterministic
       alternation. When is the semaphore simpler and lower-latency?" (Quantbox)
*/

namespace curriculum {

// Guarded recorder: no data race on the vector; the ORDER is the guarantee.
struct IntLog {
    std::mutex mu;
    std::vector<int> seq;
    void push(int v) {
        std::lock_guard<std::mutex> lock(mu);
        seq.push_back(v);
    }
};

// (1) Condition-variable state machine --------------------------------------
class ZeroEvenOddCV {
public:
    explicit ZeroEvenOddCV(int n) : n_(n) {}

    void zero(const std::function<void(int)>& printNumber) {
        for (int k = 0; k < n_; ++k) {
            std::unique_lock<std::mutex> lock(mu_);
            cv_.wait(lock, [this] { return turn_ == ZERO; });
            printNumber(0);
            // Route to whoever owns the NEXT number (num_), by parity.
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
    int num_ = 1;          // next number to print; guarded by mu_
    Turn turn_ = ZERO;     // whose move it is; guarded by mu_
    std::mutex mu_;
    std::condition_variable cv_;
};

// (2) One binary_semaphore per thread ---------------------------------------
class ZeroEvenOddSem {
public:
    explicit ZeroEvenOddSem(int n) : n_(n) {}

    void zero(const std::function<void(int)>& printNumber) {
        for (int i = 1; i <= n_; ++i) {
            zeroSem_.acquire();                 // wait my permit (starts at 1)
            printNumber(0);
            if (i % 2 == 1) oddSem_.release();  // hand the NEXT number's permit
            else            evenSem_.release();
        }
    }
    void odd(const std::function<void(int)>& printNumber) {
        for (int i = 1; i <= n_; i += 2) {
            oddSem_.acquire();
            printNumber(i);
            zeroSem_.release();                 // give zero its turn back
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
    // zero starts holding the only live permit; odd/even start blocked.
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

template <class Impl>
void demo_alternation(const char* name) {
    std::cout << "  " << name << " (n=5): ";
    auto got = run_concurrent<Impl>(5);
    for (int v : got) std::cout << v;
    auto expected5 = reference_sequence(5);
    std::cout << (got == expected5 ? "   -> OK\n" : "   -> MISMATCH\n");
    assert(got == expected5);

    constexpr int kTrials = 300;
    const int n = 50;
    auto expected = reference_sequence(n);
    for (int t = 0; t < kTrials; ++t) {
        if (run_concurrent<Impl>(n) != expected) {
            std::cout << "    FAIL: nondeterministic output on trial " << t << "\n";
            return;
        }
    }
    std::cout << "    stress n=50: " << kTrials << "/" << kTrials
              << " runs produced the identical 0102...50 sequence -> OK\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 14: Print Zero Even Odd (LeetCode 1116)\n";
    std::cout << std::string(72, '=') << "\n";

    std::cout << "Demo 1: condition-variable state machine (turn_ + num_)\n";
    curriculum::demo_alternation<curriculum::ZeroEvenOddCV>("cv");
    std::cout << "\nDemo 2: one binary_semaphore per thread (pacemaker = zero)\n";
    curriculum::demo_alternation<curriculum::ZeroEvenOddSem>("semaphore");

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Zero-Even-Odd is strict three-way alternation: a 0 before every\n"
        "     number, odd and even numbers taking turns.\n"
        "  2. cv state machine: shared {turn_, num_} under a mutex; each thread\n"
        "     waits on its turn predicate; the printer hands turn_ back to ZERO.\n"
        "  3. Semaphore version: one binary_semaphore per waiter is the natural\n"
        "     fit -- routing a wake to 1-of-3 needs 3 permit channels, not 2.\n"
        "  4. zero is the pacemaker: it releases odd's or even's permit by parity\n"
        "     of the next number; each number thread releases zero's permit back.\n"
        "  5. Prefer the semaphore for a fixed hand-off with no data-dependent\n"
        "     predicate (simpler, lower-latency: no mutex, no predicate re-check).\n"
        "     Prefer the cv when the wake condition is complex or shared.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — the wait/notify turn-based
//   coordination used to interleave the printers
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - cppreference: std::counting_semaphore — an alternative signalling
//   primitive: one semaphore per turn instead of a shared CV
//   https://en.cppreference.com/w/cpp/thread/counting_semaphore
// - Rainer Grimm (Modernes C++): "Semaphores in C++20" — using binary
//   semaphores as directed thread-to-thread signals
//   https://www.modernescpp.com/index.php/semaphores-in-c-20/
// =============================================================================
