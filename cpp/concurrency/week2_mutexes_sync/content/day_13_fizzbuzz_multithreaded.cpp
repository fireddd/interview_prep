#include <cassert>
#include <condition_variable>
#include <functional>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Day 13: Fizz Buzz Multithreaded  (LeetCode 1195)
================================================

The problem, from LeetCode 1195 ("Fizz Buzz Multithreaded"): you are given an
integer n and FOUR threads sharing one object. They must cooperatively print the
FizzBuzz sequence for 1..n, but each thread owns exactly one job:

    - the "fizzbuzz" thread prints "fizzbuzz" for numbers divisible by 15,
    - the "fizz" thread prints "fizz"     for numbers divisible by 3 (not 5),
    - the "buzz" thread prints "buzz"     for numbers divisible by 5 (not 3),
    - the "number" thread prints the integer itself for all other numbers.

For n = 15 the required output is:
    1 2 fizz 4 buzz fizz 7 8 fizz buzz 11 fizz 13 14 fizzbuzz

All four threads run at once, so at any moment three of them must be ASLEEP while
the one that owns the current number does its single print and steps the counter.
This turn-taking coordination is the exact thing SIG and Jane Street ask you to
build by hand.

The mental model is a single shared counter `current_` (the number about to be
printed) guarded by a mutex, plus a condition variable that every thread sleeps
on. Each thread's wait predicate is "either we are done, OR it is my turn for
current_". Exactly one thread's predicate is true for any given value of
current_, so exactly one wakes, prints, increments current_, and re-notifies.
The others check their predicate, find it false, and go back to sleep.

Why notify_all and not notify_one? -- the question Jane Street drills:
notify_one wakes ONE waiter chosen by the implementation, and it may not be the
one whose predicate is now true. Concretely, suppose current_ = 3 (a "fizz"
turn). The number thread just printed "2", set current_ = 3, and called
notify_one. Three threads are asleep: fizz, buzz, fizzbuzz. The runtime happens
to wake the BUZZ thread. buzz re-checks its predicate (3 % 5 != 0) -> false, so
it returns to wait() WITHOUT notifying anyone. Now all four threads are asleep
with no pending notification: the whole program is deadlocked, permanently, even
though fizz was ready to run. notify_all wakes every waiter, so the one true
predicate (fizz) always gets its chance; the spurious wakers just re-sleep. With
a single shared condition and heterogeneous predicates, notify_all is the correct
choice; notify_one is only safe when every waiter is interchangeable.

What you will be able to do after this lesson:
    - Coordinate N threads around one shared counter with a cv state machine.
    - Write per-thread wait predicates that isolate exactly one runnable thread.
    - Explain precisely why notify_one deadlocks here and notify_all does not.
    - Signal termination to all worker threads cleanly (current_ > n).

Interview checkpoints:
    - "Implement multithreaded FizzBuzz with four coordinating threads. How does
       a guarded state variable + notify_all let exactly one proceed?" (SIG)
    - "Why notify_all instead of notify_one? Show the stalling interleaving."
       (Jane Street)
*/

namespace curriculum {

// Records the produced tokens in order, guarded so there is no data race on the
// vector (the ORDER is what the coordination guarantees).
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

    // printFizz/printBuzz/printFizzBuzz take no argument; printNumber takes the
    // integer -- matching the LeetCode 1195 callback signatures.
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
    // All of these read current_/n_ under the held lock.
    bool done_() const { return current_ > n_; }
    static bool isFizzBuzz_(int v) { return v % 15 == 0; }
    static bool isFizz_(int v)     { return v % 3 == 0 && v % 5 != 0; }
    static bool isBuzz_(int v)     { return v % 5 == 0 && v % 3 != 0; }
    static bool isNumber_(int v)   { return v % 3 != 0 && v % 5 != 0; }

    void advance_() {
        ++current_;
        cv_.notify_all();  // wake ALL waiters; only the next owner will proceed
    }

    const int n_;
    int current_ = 1;          // shared datum: the number about to be printed
    std::mutex mu_;            // protects current_
    std::condition_variable cv_;
};

// Single-threaded reference so we can assert the concurrent run matches exactly.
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

void demo_correct_sequence() {
    std::cout << "Demo 1: four threads coordinate to print FizzBuzz 1..15\n";
    const int n = 15;
    auto expected = reference_sequence(n);
    auto got = run_concurrent(n);
    bool ok = (got == expected);
    std::cout << "  produced: ";
    for (const auto& t : got) std::cout << t << ' ';
    std::cout << "\n  matches single-threaded reference -> " << (ok ? "OK\n" : "MISMATCH\n");
    assert(ok);
}

void demo_stress_determinism() {
    std::cout << "Demo 2: run n=100 many times; output must be IDENTICAL each run\n";
    constexpr int kTrials = 200;
    const int n = 100;
    auto expected = reference_sequence(n);
    for (int t = 0; t < kTrials; ++t) {
        if (run_concurrent(n) != expected) {
            std::cout << "  FAIL: nondeterministic output on trial " << t << "\n";
            return;
        }
    }
    std::cout << "  " << kTrials << "/" << kTrials
              << " runs produced the exact same " << expected.size()
              << "-token sequence -> OK\n";
}

void demo_why_notify_all() {
    std::cout << "Demo 3: why notify_all, not notify_one\n";
    std::cout <<
        "  State: current_ = 3 (a 'fizz' turn). Asleep: fizz, buzz, fizzbuzz.\n"
        "  The number thread printed '2', set current_=3, called notify_one.\n"
        "  Runtime wakes BUZZ. buzz checks 3%5!=0 -> predicate false -> re-waits\n"
        "  WITHOUT notifying anyone. Now all four threads sleep with no pending\n"
        "  wakeup: permanent deadlock, even though fizz was ready.\n"
        "  notify_all wakes fizz, buzz AND fizzbuzz; only fizz's predicate is\n"
        "  true, so fizz runs and the spurious wakers just re-sleep. Rule: with a\n"
        "  single cv and DIFFERENT per-thread predicates, use notify_all.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 13: Fizz Buzz Multithreaded (LeetCode 1195)\n";
    std::cout << std::string(72, '=') << "\n";

    curriculum::demo_correct_sequence();
    std::cout << '\n';
    curriculum::demo_stress_determinism();
    std::cout << '\n';
    curriculum::demo_why_notify_all();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Turn-taking = one guarded shared counter (current_) + a cv every\n"
        "     thread sleeps on. The mutex protects current_.\n"
        "  2. Each thread's wait predicate isolates exactly one runnable thread\n"
        "     per value of current_, so exactly one wakes and prints.\n"
        "  3. Wait on a PREDICATE (cv.wait(lock, pred)) to absorb spurious\n"
        "     wakeups and re-check after every notify.\n"
        "  4. Use notify_all: with heterogeneous predicates, notify_one can wake\n"
        "     the wrong waiter, which re-sleeps and deadlocks the whole system.\n"
        "  5. Terminate by letting current_ exceed n; every predicate then admits\n"
        "     a 'done' branch so all four threads exit and can be joined.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — coordinating four workers
//   on a shared counter with predicate-guarded waits
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Rainer Grimm (Modernes C++): "Condition Variables" — turn-taking
//   between threads via a shared state and notify_all
//   https://www.modernescpp.com/index.php/condition-variables/
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 —
//   synchronizing operations and communicating turns between threads
// =============================================================================
