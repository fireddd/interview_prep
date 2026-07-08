#include <chrono>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>

using namespace std::chrono_literals;

/*
Day 7: Deadlocks -- Diagnosis and Prevention
============================================

A DEADLOCK is a set of threads each blocked forever, waiting on a resource that
another blocked thread in the set holds. Nobody moves; the program hangs. The
classic recipe is two mutexes taken in opposite orders:

    Thread 1: lock A, then lock B
    Thread 2: lock B, then lock A

If Thread 1 holds A and Thread 2 holds B, each now waits for the lock the other
holds -- forever. This is a LOCK-ORDER INVERSION.

Coffman's four conditions (E. G. Coffman, 1971) are necessary and sufficient:
ALL FOUR must hold simultaneously for deadlock, so removing ANY ONE prevents it.

  1. MUTUAL EXCLUSION   -- a resource is held in a non-shareable mode (a mutex).
  2. HOLD AND WAIT      -- a thread holds one resource while waiting for another.
  3. NO PREEMPTION      -- a resource can't be forcibly taken; only the holder
                           releases it.
  4. CIRCULAR WAIT      -- there's a cycle in the "who waits for whom" graph.

The cheapest one to break in practice is CIRCULAR WAIT, via a global LOCK
ORDERING: pick a total order on all mutexes and always acquire them in that
order. No cycle can form, so no deadlock. C++ gives you this for free:

  - std::scoped_lock(m1, m2, ...) and std::lock(m1, m2, ...) acquire multiple
    mutexes with a deadlock-AVOIDANCE algorithm (a try-and-back-off scheme): they
    never hold one while blocking on another, so no lock-order inversion is
    possible regardless of the order you list them. scoped_lock is the RAII
    wrapper you should reach for whenever a thread needs two or more mutexes.

Related failure modes interviewers pair with deadlock:
  - LIVELOCK: threads are NOT blocked -- they keep running -- but their states
    keep changing in response to each other so no real work completes (two people
    stepping side to side in a hallway). A try_lock-with-retry loop that always
    backs off in lockstep can livelock. Fix with randomized backoff or ordering.
  - LOCK CONVOY: many threads queue on one hot lock; throughput collapses even
    though there's no deadlock. Distinguish by symptom: deadlock = 0% CPU, total
    hang; livelock = 100% CPU, no progress; convoy = high contention, crawling
    progress.

We reproduce the deadlock SAFELY: the inversion runs in a DISABLED, clearly
labeled branch (never invoked), and the live demo uses try_lock_for with a
timeout so the program always terminates and prints what happened. Then we show
the two fixes: consistent ordering, and std::scoped_lock.

What you will be able to do after this lesson:
    - Derive the four Coffman conditions and break any one to prevent deadlock.
    - Recognize a lock-order inversion in code.
    - Fix it with a consistent global lock order or std::scoped_lock.
    - Distinguish deadlock from livelock and lock convoy.

Interview checkpoints:
    - "Two threads lock two mutexes in opposite order -- find and fix the deadlock."
    - "How does std::scoped_lock give deadlock-free multi-lock acquisition?"
    - "Prove removing any one Coffman condition prevents deadlock."
    - "What is livelock, and how can a try_lock-backoff loop cause it?"
*/


namespace curriculum {

struct Account {
    std::timed_mutex mu;
    long long balance;
};

// --- The BROKEN transfer: locks 'from' then 'to' -----------------------------
// If thread X transfers A->B (locks A then B) while thread Y transfers B->A
// (locks B then A), they can deadlock. We make it OBSERVABLE and SAFE by using
// try_lock_for with a timeout on the second lock: on inversion the second lock
// times out, we report the (avoided) deadlock, and the program continues.
// This is the "clearly-labeled" reproduction -- it detects the hang instead of
// hanging.
bool broken_transfer(Account& from, Account& to, long long amt) {
    std::unique_lock<std::timed_mutex> l1(from.mu);   // lock the FIRST account
    std::this_thread::sleep_for(10ms);                // widen the race window
    // Try to lock the SECOND account, but only for a bounded time. Under a
    // lock-order inversion the other thread holds it and never yields -> timeout.
    std::unique_lock<std::timed_mutex> l2(to.mu, std::defer_lock);
    if (!l2.try_lock_for(50ms)) {
        return false;   // could not get both locks -> deadlock avoided by timeout
    }
    from.balance -= amt;
    to.balance += amt;
    return true;
}

void demo_deadlock_detected_via_timeout() {
    std::cout << "Demo 1: lock-order inversion (detected via timeout)\n";
    Account a{{}, 1000}, b{{}, 1000};
    bool ok_ab = true, ok_ba = true;

    // Thread 1 does A->B (locks A then B); Thread 2 does B->A (locks B then A).
    // Opposite orders -> the inversion that can deadlock.
    std::thread t1([&] { ok_ab = broken_transfer(a, b, 100); });
    std::thread t2([&] { ok_ba = broken_transfer(b, a, 100); });
    t1.join();
    t2.join();

    std::cout << "  A->B transfer succeeded? " << std::boolalpha << ok_ab << "\n";
    std::cout << "  B->A transfer succeeded? " << ok_ba << "\n";
    if (!ok_ab || !ok_ba) {
        std::cout << "  -> at least one timed out: the opposite lock orders formed\n"
                     "     a circular wait. With plain lock() (no timeout) this is\n"
                     "     a permanent hang.\n";
    } else {
        std::cout << "  -> both happened to serialize this run; the BUG is still\n"
                     "     present (inversion is timing-dependent).\n";
    }
}

// --- FIX 1: consistent global lock ordering ----------------------------------
// Break CIRCULAR WAIT: always lock the lower-addressed account first, so every
// thread acquires in the same total order. No cycle can form -> no deadlock,
// even with plain blocking lock() and no timeout.
bool ordered_transfer(Account& from, Account& to, long long amt) {
    if (&from == &to) return true;   // same account: no-op, and avoids double-locking
                                     // a non-recursive mutex (would self-deadlock)
    Account* first  = &from;
    Account* second = &to;
    if (first > second) std::swap(first, second);   // global order by address
    std::lock_guard<std::timed_mutex> l1(first->mu);
    std::lock_guard<std::timed_mutex> l2(second->mu);
    from.balance -= amt;
    to.balance += amt;
    return true;
}

void demo_fix_ordering() {
    std::cout << "Demo 2: FIX -- consistent lock ordering breaks circular wait\n";
    Account a{{}, 1000}, b{{}, 1000};
    // Many opposite-direction transfers hammering the same two accounts. With
    // ordering there is no inversion, so this never hangs.
    std::thread t1([&] { for (int i = 0; i < 100000; ++i) ordered_transfer(a, b, 1); });
    std::thread t2([&] { for (int i = 0; i < 100000; ++i) ordered_transfer(b, a, 1); });
    t1.join();
    t2.join();
    std::cout << "  100k opposite transfers each way completed, no hang. "
              << "a=" << a.balance << " b=" << b.balance
              << " (sum " << (a.balance + b.balance) << " conserved)\n";
}

// --- FIX 2: std::scoped_lock acquires both at once, deadlock-free -------------
// scoped_lock uses std::lock's algorithm: it never holds one while blocking on
// another, so listing them in any order is safe. This is the idiomatic fix.
bool scoped_transfer(Account& from, Account& to, long long amt) {
    std::scoped_lock lk(from.mu, to.mu);   // both mutexes, deadlock-free
    from.balance -= amt;
    to.balance += amt;
    return true;
}

void demo_fix_scoped_lock() {
    std::cout << "Demo 3: FIX -- std::scoped_lock(from, to) (deadlock-free)\n";
    Account a{{}, 1000}, b{{}, 1000};
    std::thread t1([&] { for (int i = 0; i < 100000; ++i) scoped_transfer(a, b, 1); });
    std::thread t2([&] { for (int i = 0; i < 100000; ++i) scoped_transfer(b, a, 1); });
    t1.join();
    t2.join();
    std::cout << "  100k opposite transfers each way completed, no hang. "
              << "a=" << a.balance << " b=" << b.balance
              << " (sum " << (a.balance + b.balance) << " conserved)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 7: Deadlocks\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_deadlock_detected_via_timeout();
    std::cout << '\n';
    curriculum::demo_fix_ordering();
    std::cout << '\n';
    curriculum::demo_fix_scoped_lock();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Deadlock = threads each blocked forever on a resource another holds.\n"
        "     The classic cause is a lock-order inversion (A-then-B vs B-then-A).\n"
        "  2. Coffman's four conditions -- mutual exclusion, hold-and-wait, no\n"
        "     preemption, circular wait -- must ALL hold; break any one to prevent\n"
        "     deadlock. Circular wait is cheapest to break.\n"
        "  3. Break circular wait with a consistent GLOBAL lock ordering (e.g. by\n"
        "     address): every thread acquires mutexes in the same order.\n"
        "  4. std::scoped_lock / std::lock acquire multiple mutexes deadlock-free\n"
        "     (they never hold one while blocking on another). Use scoped_lock.\n"
        "  5. Livelock (100% CPU, no progress) and lock convoy (crawling progress)\n"
        "     differ from deadlock (0% CPU, total hang) -- diagnose by symptom.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::lock — locks several mutexes at once using a
//   deadlock-avoidance algorithm (all-or-nothing)
//   https://en.cppreference.com/w/cpp/thread/lock
// - cppreference: std::scoped_lock — C++17 RAII wrapper that locks
//   multiple mutexes deadlock-free in a single declaration
//   https://en.cppreference.com/w/cpp/thread/scoped_lock
// - C++ Core Guidelines CP.21 — use std::lock() or std::scoped_lock to
//   acquire multiple mutexes, never lock them one at a time
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp21-use-stdlock-or-stdscoped_lock-to-acquire-multiple-mutexes
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.3 —
//   avoiding deadlock with lock ordering and std::lock
// =============================================================================
