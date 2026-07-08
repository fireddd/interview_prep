#include <atomic>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 41: Lock-Free Theory -- Progress Guarantees and CAS
=======================================================

"Lock-free" is a precise term, not a synonym for "fast" or "no mutex". It is one
of a ladder of *progress guarantees* that describe what the system promises when
threads are scheduled adversarially -- including a thread being paused for an
arbitrarily long time in the middle of an operation.

    blocking          If a thread holding a lock is descheduled, everyone else
                      waiting on that lock makes NO progress. A mutex is
                      blocking. So is a spinlock -- no mutex, still blocking.

    obstruction-free   A thread makes progress if it runs ALONE for long enough
                      (no contention). Weakest non-blocking guarantee.

    lock-free          Out of all threads contending, AT LEAST ONE always makes
                      progress in a bounded number of steps. The system as a
                      whole never stalls, but an individual thread can starve
                      (its CAS keeps losing). A CAS retry loop is lock-free.

    wait-free          EVERY thread finishes its operation in a bounded number
                      of its own steps, regardless of others. Strongest, hardest,
                      often slower in the common case. `fetch_add` on a counter
                      is wait-free (the hardware does it in one bounded step).

The engine under lock-free code is atomic read-modify-write (RMW). The universal
one is compare-and-swap (CAS): `compare_exchange(expected, desired)` atomically
checks whether the atomic still equals `expected`; if so it stores `desired` and
returns true, otherwise it loads the current value into `expected` and returns
false. You build lock-free algorithms as "read a snapshot, compute a new value,
CAS it in, retry if someone changed it."

A subtlety interviewers love: a *spinlock is not lock-free*. It has no mutex, but
if the thread holding the spinlock is paused, every spinner busy-waits forever --
no thread makes progress. Non-blocking is about the guarantee, not the syntax.

What you will be able to do after this lesson:
    - Define blocking / obstruction-free / lock-free / wait-free and classify a
      given algorithm.
    - Explain the CAS contract and write a correct CAS retry loop.
    - Say why fetch_add is wait-free but a CAS loop is only lock-free.
    - Name the linearization point of an operation.

Interview checkpoints:
    - "Is a spinlock lock-free? Justify with the progress definitions."
    - "Which guarantee does a CAS-loop counter give, and why not wait-free?"
    - "What is a linearization point?"
*/


namespace curriculum {

// --- CAS retry loop: apply an arbitrary function to an atomic (lock-free) -----
// This is THE lock-free idiom. It is lock-free (some thread always wins a round)
// but not wait-free (a given thread can lose its CAS unboundedly under load).
template <class F>
int atomic_update(std::atomic<int>& a, F fn) {
    int cur = a.load(std::memory_order_relaxed);
    int next;
    do {
        next = fn(cur);
        // On failure, compare_exchange reloads cur with the current value.
    } while (!a.compare_exchange_weak(cur, next,
                                      std::memory_order_acq_rel,
                                      std::memory_order_relaxed));
    return next;  // the value we successfully installed
}

// --- Demo 1: fetch_add (wait-free) vs a CAS loop (lock-free) give same result -
void demo_counter_guarantees() {
    std::cout << "Demo 1: wait-free fetch_add vs lock-free CAS loop\n";
    std::atomic<int> wait_free{0};
    std::atomic<int> lock_free{0};
    constexpr int kThreads = 8, kPer = 10000;

    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t) {
        ts.emplace_back([&] {
            for (int i = 0; i < kPer; ++i) {
                wait_free.fetch_add(1, std::memory_order_relaxed);   // one bounded step
                atomic_update(lock_free, [](int x) { return x + 1; }); // may retry
            }
        });
    }
    for (auto& th : ts) th.join();
    const int expected = kThreads * kPer;
    std::cout << "  fetch_add (wait-free) = " << wait_free.load()
              << ", CAS-loop (lock-free) = " << lock_free.load()
              << " (expected " << expected << ") -> "
              << (wait_free == expected && lock_free == expected ? "both correct\n"
                                                                 : "MISMATCH\n");
}

// --- Demo 2: a CAS loop can compute things fetch_add cannot (running max) ------
// There is no hardware fetch_max on most CPUs, so we CAS. Still lock-free.
void demo_atomic_max() {
    std::cout << "Demo 2: lock-free running maximum via CAS (no hardware fetch_max)\n";
    std::atomic<int> hi{0};
    auto update_max = [&](int candidate) {
        int cur = hi.load(std::memory_order_relaxed);
        while (candidate > cur &&
               !hi.compare_exchange_weak(cur, candidate,
                                         std::memory_order_acq_rel,
                                         std::memory_order_relaxed)) {
            // cur refreshed; loop. If candidate <= cur we stop.
        }
    };
    std::vector<std::thread> ts;
    for (int t = 1; t <= 8; ++t)
        ts.emplace_back([&, t] { update_max(t * 100); });
    for (auto& th : ts) th.join();
    std::cout << "  final max = " << hi.load() << " (expected 800)\n";
}

// --- Demo 3: a spinlock is NOT lock-free (blocking) ---------------------------
// We build a correct test-and-set spinlock and USE it correctly, but the point
// is conceptual: if the holder is paused, spinners make zero progress. We show
// it protects a counter (correct) while naming why it fails the lock-free bar.
class SpinLock {
public:
    void lock() {
        // Spin until we flip the flag from false to true. acquire on success.
        while (flag_.exchange(true, std::memory_order_acquire)) {
            // busy-wait; a real spinlock would _mm_pause() here.
        }
    }
    void unlock() { flag_.store(false, std::memory_order_release); }
private:
    std::atomic<bool> flag_{false};
};

void demo_spinlock_is_blocking() {
    std::cout << "Demo 3: a spinlock guards correctly but is BLOCKING, not lock-free\n";
    SpinLock sl;
    long long counter = 0;
    std::vector<std::thread> ts;
    for (int t = 0; t < 8; ++t) {
        ts.emplace_back([&] {
            for (int i = 0; i < 10000; ++i) {
                sl.lock();
                ++counter;        // critical section
                sl.unlock();
            }
        });
    }
    for (auto& th : ts) th.join();
    std::cout << "  counter = " << counter << " (expected 80000)\n";
    std::cout << "  NOTE: if a holder were descheduled mid-section, every other\n"
                 "  thread would spin forever -> no system progress -> BLOCKING.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 41: Lock-Free Theory -- Progress Guarantees and CAS\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_counter_guarantees();
    std::cout << '\n';
    curriculum::demo_atomic_max();
    std::cout << '\n';
    curriculum::demo_spinlock_is_blocking();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Progress ladder: blocking < obstruction-free < lock-free < wait-free.\n"
        "  2. Lock-free = the SYSTEM always advances (some thread wins each round);\n"
        "     an individual thread may still starve. wait-free bounds EVERY thread.\n"
        "  3. CAS contract: compare_exchange(expected,desired) installs desired iff\n"
        "     the atomic still equals expected; else it reloads expected. Retry.\n"
        "  4. fetch_add is wait-free (one bounded RMW); a CAS loop is only lock-free.\n"
        "  5. A spinlock has no mutex but is still BLOCKING -- non-blocking is a\n"
        "     guarantee about progress, not about avoiding the word 'lock'.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Wikipedia: Non-blocking algorithm — the precise ladder of progress
//   guarantees (obstruction-, lock-, wait-free) —
//   https://en.wikipedia.org/wiki/Non-blocking_algorithm
// - cppreference std::atomic::compare_exchange — CAS semantics and the weak
//   vs strong forms, including spurious failure —
//   https://en.cppreference.com/w/cpp/atomic/atomic/compare_exchange
// - Fedor Pikus, CppCon 2015 — "Live Lock-Free or Deadlock" Part 1 —
//   practical lock-free programming from first principles —
//   https://www.youtube.com/watch?v=lVBvHbJsg5Y
// =============================================================================
