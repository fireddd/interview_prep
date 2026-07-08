#include <atomic>
#include <cassert>
#include <iostream>
#include <mutex>
#include <numeric>
#include <semaphore>
#include <string>
#include <thread>
#include <vector>

/*
Day 11: Dining Philosophers -- Deadlock-Free
============================================

Five philosophers sit around a table; a single fork lies between each pair. To
eat, a philosopher needs BOTH the fork on the left and the fork on the right.
The forks are the shared resources; each is a std::mutex. The puzzle is the
textbook model for *deadlock*: the failure where a set of threads each hold a
resource and each wait forever for a resource another holds, so none proceeds.

The naive solution deadlocks. If every philosopher does "pick up my LEFT fork,
then my RIGHT fork," picture all five grabbing their left fork at the same
instant. Now every fork is held, and every philosopher is blocked waiting for
the right fork that a neighbor holds. Nobody yields, nobody eats -- the program
hangs. (We do NOT run that version; a hung program teaches nothing. We narrate
the interleaving instead.)

Deadlock needs all FOUR of Coffman's conditions to hold at once; break any ONE
and deadlock is impossible:

  1. Mutual exclusion   -- a fork is held by at most one philosopher. (Inherent
                           to a mutex; we keep it.)
  2. Hold-and-wait      -- a philosopher holds one fork while waiting for another.
  3. No preemption      -- you cannot forcibly take a fork from someone.
  4. Circular wait      -- there is a cycle: P0 waits on P1's fork, ... , P4 waits
                           on P0's fork. THIS is the one easiest to break.

Three standard fixes, each attacking a different condition, all shown running
below with a proof of forward progress (every philosopher eats N times and the
program terminates):

  A. Resource ordering (breaks CIRCULAR WAIT). Number the forks and ALWAYS lock
     the lower-numbered fork first. A cycle needs someone to grab a high fork
     then wait on a low one while someone else does the reverse; if everyone
     takes low-then-high, no cycle can form. Philosopher 4 (forks 4 and 0) grabs
     fork 0 first, not fork 4 -- that asymmetry is what saves the table.

  B. std::scoped_lock (breaks HOLD-AND-WAIT). scoped_lock(m1, m2) locks BOTH
     mutexes as one all-or-nothing step using the std::lock deadlock-avoidance
     algorithm (a lock/try_lock/back-off dance). You never end up holding one
     while blocked on the other, so hold-and-wait never arises. This is the
     idiomatic C++ answer and the one to reach for by default.

  C. try_lock + backoff (breaks HOLD-AND-WAIT via voluntary release). Take the
     first fork; TRY the second without blocking. If the try fails, put the first
     fork back down, back off (yield), and retry from scratch. Because you never
     block while holding a fork, no deadlock -- but watch for *livelock*, where
     everyone keeps grabbing and releasing in lockstep and no one progresses;
     randomized/staggered backoff avoids it.

Deadlock-free is not the same as starvation-free. Even a correct solution can let
one unlucky philosopher wait arbitrarily long while neighbors keep eating (DE
Shaw probes exactly this). Termination in a bounded loop is guaranteed here, but
*bounded waiting* -- a hard cap on how long any one philosopher waits -- needs an
extra mechanism. We show one: an arbitrator (a counting_semaphore that seats at
most N-1 philosophers at once), which both prevents deadlock and bounds waiting.

What you will be able to do after this lesson:
    - Name the four Coffman conditions and which fix breaks which.
    - Write a dining-philosophers table that provably terminates with each
      philosopher having eaten the same number of times.
    - Fix a two-mutex ordering deadlock THREE ways: lock ordering, scoped_lock,
      and try_lock with backoff (the Citadel question, verbatim).
    - Explain the residual starvation risk and how an arbitrator bounds waiting.

Interview checkpoints:
    - "Solve dining philosophers so it never deadlocks. How does resource
       ordering break circular wait, and how does std::scoped_lock lock multiple
       mutexes atomically?" (Jane Street)
    - "Your deadlock-free solution still starves one philosopher. What causes it
       and how do you guarantee bounded waiting?" (DE Shaw)
    - "Two mutexes locked in different orders on two threads deadlock. Fix it
       three ways." (Citadel)
*/

namespace curriculum {

std::mutex g_cout_mu;
void say(const std::string& line) {
    std::lock_guard<std::mutex> lk(g_cout_mu);
    std::cout << line << '\n';
}

constexpr int kPhilosophers = 5;
constexpr int kMealsEach    = 2000;   // each philosopher must eat this many times

// Every philosopher p uses forks[p] (left) and forks[(p+1)%N] (right). A fork is
// shared by two neighbors, so `uses[f]` (guarded by forks[f]) is genuinely
// contended: only correct locking keeps its count exact. After the run, fork f
// must have been used exactly 2*kMealsEach times (kMealsEach by each neighbor).

// --- Demo 0: narrate the deadlock (do not run it) -----------------------------
void demo_deadlock_explained() {
    say("Demo 0: why the naive left-then-right table DEADLOCKS (narrated)");
    say("  All 5 grab their LEFT fork at once -> every fork held.");
    say("  Every philosopher now waits for the RIGHT fork a neighbor holds.");
    say("  Coffman: mutual-exclusion + hold-and-wait + no-preemption +");
    say("  circular-wait all hold -> no progress. Break any one to fix it.");
}

// --- Fix A: resource ordering (lock the lower-indexed fork first) -------------
void dine_ordered(std::vector<std::mutex>& forks, std::vector<long>& uses,
                  int left, int right) {
    int lo = std::min(left, right);
    int hi = std::max(left, right);
    std::lock_guard<std::mutex> g_lo(forks[static_cast<std::size_t>(lo)]);  // ALWAYS low first
    std::lock_guard<std::mutex> g_hi(forks[static_cast<std::size_t>(hi)]);
    ++uses[static_cast<std::size_t>(left)];
    ++uses[static_cast<std::size_t>(right)];
}

// --- Fix B: std::scoped_lock (both forks acquired atomically) -----------------
void dine_scoped(std::vector<std::mutex>& forks, std::vector<long>& uses,
                 int left, int right) {
    std::scoped_lock lk(forks[static_cast<std::size_t>(left)],
                        forks[static_cast<std::size_t>(right)]);  // order-independent
    ++uses[static_cast<std::size_t>(left)];
    ++uses[static_cast<std::size_t>(right)];
}

// --- Fix C: try_lock + backoff (never block while holding a fork) -------------
void dine_try_backoff(std::vector<std::mutex>& forks, std::vector<long>& uses,
                      int left, int right, std::atomic<long>& retries) {
    for (;;) {
        std::unique_lock<std::mutex> l1(forks[static_cast<std::size_t>(left)],
                                        std::try_to_lock);
        if (!l1.owns_lock()) { retries.fetch_add(1); std::this_thread::yield(); continue; }
        std::unique_lock<std::mutex> l2(forks[static_cast<std::size_t>(right)],
                                        std::try_to_lock);
        if (!l2.owns_lock()) {
            l1.unlock();                       // drop the first fork before backing off
            retries.fetch_add(1);
            std::this_thread::yield();
            continue;
        }
        ++uses[static_cast<std::size_t>(left)];
        ++uses[static_cast<std::size_t>(right)];
        return;
    }
}

// Run a full table with a given per-meal strategy, then verify forward progress.
template <class DineOnce>
void run_table(const std::string& label, DineOnce dine_once) {
    std::vector<std::mutex> forks(kPhilosophers);
    std::vector<long> uses(kPhilosophers, 0);

    std::vector<std::thread> table;
    for (int p = 0; p < kPhilosophers; ++p) {
        table.emplace_back([&, p] {
            int left  = p;
            int right = (p + 1) % kPhilosophers;
            for (int m = 0; m < kMealsEach; ++m)
                dine_once(forks, uses, left, right);
        });
    }
    for (auto& t : table) t.join();   // if this returns, the table did NOT deadlock

    long total = std::accumulate(uses.begin(), uses.end(), 0L);
    long expected = 2L * kPhilosophers * kMealsEach;   // 2 forks per meal
    for (long u : uses) assert(u == 2L * kMealsEach);  // each fork used by 2 neighbors
    assert(total == expected);
    say("  " + label + ": terminated, no deadlock; fork-uses total = " +
        std::to_string(total) + " (expected " + std::to_string(expected) + ").");
}

void demo_three_table_fixes() {
    say("Demo 1: three deadlock-free tables, each proves forward progress");
    run_table("resource ordering", dine_ordered);
    run_table("std::scoped_lock ", dine_scoped);
    std::atomic<long> retries{0};
    run_table("try_lock + backoff",
              [&](std::vector<std::mutex>& f, std::vector<long>& u, int l, int r) {
                  dine_try_backoff(f, u, l, r, retries);
              });
    say("  (try_lock path backed off " + std::to_string(retries.load()) +
        " times -- work it avoided blocking on.)");
}

// --- Demo 2: the Citadel two-mutex question, fixed three ways ------------------
// Given two mutexes locked in OPPOSITE orders on two threads (the classic
// deadlock), fix it three ways. Each fix runs two threads that both bump a shared
// counter under both mutexes; if the program returns and the count is exact,
// there was no deadlock and no lost update.
void demo_two_mutex_three_fixes() {
    say("Demo 2: two mutexes, opposite lock orders -> deadlock; three fixes");
    constexpr long kIters = 100000;
    const long kExpected = 2 * kIters;

    // Fix 1: consistent lock ORDERING -- both threads lock m1 then m2.
    {
        std::mutex m1, m2;
        long counter = 0;
        auto work = [&] {
            for (long i = 0; i < kIters; ++i) {
                std::lock_guard<std::mutex> a(m1);   // same order on both threads
                std::lock_guard<std::mutex> b(m2);
                ++counter;
            }
        };
        std::thread t1(work), t2(work);
        t1.join(); t2.join();
        assert(counter == kExpected);
        say("  fix 1 lock ordering : counter = " + std::to_string(counter) + " ok");
    }

    // Fix 2: std::scoped_lock -- acquires both atomically, order irrelevant.
    {
        std::mutex m1, m2;
        long counter = 0;
        auto work_ab = [&] {
            for (long i = 0; i < kIters; ++i) {
                std::scoped_lock lk(m1, m2);
                ++counter;
            }
        };
        auto work_ba = [&] {
            for (long i = 0; i < kIters; ++i) {
                std::scoped_lock lk(m2, m1);   // OPPOSITE argument order -- still safe
                ++counter;
            }
        };
        std::thread t1(work_ab), t2(work_ba);
        t1.join(); t2.join();
        assert(counter == kExpected);
        say("  fix 2 scoped_lock   : counter = " + std::to_string(counter) + " ok");
    }

    // Fix 3: try_lock with backoff -- never hold one while blocking on the other.
    {
        std::mutex m1, m2;
        long counter = 0;
        auto work = [&] {
            for (long i = 0; i < kIters; ++i) {
                for (;;) {
                    std::unique_lock<std::mutex> a(m1, std::try_to_lock);
                    if (!a.owns_lock()) { std::this_thread::yield(); continue; }
                    std::unique_lock<std::mutex> b(m2, std::try_to_lock);
                    if (!b.owns_lock()) { a.unlock(); std::this_thread::yield(); continue; }
                    ++counter;
                    break;
                }
            }
        };
        std::thread t1(work), t2(work);
        t1.join(); t2.join();
        assert(counter == kExpected);
        say("  fix 3 try + backoff : counter = " + std::to_string(counter) + " ok");
    }
}

// --- Demo 3: starvation vs bounded waiting (an arbitrator) --------------------
// Deadlock-free still allows starvation. An ARBITRATOR fixes both: a counting
// semaphore that admits at most N-1 philosophers to the fork-grabbing region at
// once. With one seat always empty, at least one philosopher can always get both
// forks, so even NAIVE left-then-right grabbing cannot deadlock -- and no one
// waits indefinitely, because a seat frees on every meal. This directly answers
// "how do you guarantee bounded waiting?"
void demo_arbitrator() {
    say("Demo 3: an arbitrator (semaphore, N-1 seats) -> deadlock-free + fair");
    std::vector<std::mutex> forks(kPhilosophers);
    std::vector<long> meals(kPhilosophers, 0);
    // At most N-1 philosophers may hold seats simultaneously.
    std::counting_semaphore<kPhilosophers> seats(kPhilosophers - 1);

    std::vector<std::thread> table;
    for (int p = 0; p < kPhilosophers; ++p) {
        table.emplace_back([&, p] {
            int left  = p;
            int right = (p + 1) % kPhilosophers;
            for (int m = 0; m < kMealsEach; ++m) {
                seats.acquire();                       // take a seat (blocks if N-1 seated)
                // Even naive left-then-right is safe now: a cycle needs all N
                // seated, but at most N-1 ever are.
                std::lock_guard<std::mutex> gl(forks[static_cast<std::size_t>(left)]);
                std::lock_guard<std::mutex> gr(forks[static_cast<std::size_t>(right)]);
                ++meals[static_cast<std::size_t>(p)];
                seats.release();                       // free the seat
            }
        });
    }
    for (auto& t : table) t.join();

    long total = std::accumulate(meals.begin(), meals.end(), 0L);
    for (long m : meals) assert(m == kMealsEach);      // everyone ate their full share
    say("  every philosopher ate " + std::to_string(kMealsEach) +
        " times; total meals = " + std::to_string(total) + " -> no starvation.");
    assert(total == static_cast<long>(kPhilosophers) * kMealsEach);
}

}  // namespace curriculum

int main() {
    std::cout << "Day 11: Dining Philosophers -- Deadlock-Free\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_deadlock_explained();
    std::cout << '\n';
    curriculum::demo_three_table_fixes();
    std::cout << '\n';
    curriculum::demo_two_mutex_three_fixes();
    std::cout << '\n';
    curriculum::demo_arbitrator();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Deadlock needs all four Coffman conditions: mutual exclusion,\n"
        "     hold-and-wait, no preemption, circular wait. Break ONE to prevent it.\n"
        "  2. Resource ordering (lock the lower index first) breaks CIRCULAR WAIT --\n"
        "     the asymmetric philosopher is what saves the table.\n"
        "  3. std::scoped_lock(m1, m2) acquires both atomically and is order-\n"
        "     independent -- the default C++ fix; breaks HOLD-AND-WAIT.\n"
        "  4. try_lock + backoff never blocks while holding a fork (no deadlock),\n"
        "     but can LIVELOCK -- use randomized/staggered backoff.\n"
        "  5. Deadlock-free != starvation-free. An arbitrator (semaphore seating\n"
        "     N-1) both prevents deadlock and bounds waiting for fairness.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::scoped_lock — acquire both forks atomically to
//   make the classic circular-wait deadlock impossible
//   https://en.cppreference.com/w/cpp/thread/scoped_lock
// - cppreference: std::lock — the deadlock-avoidance primitive beneath
//   scoped_lock's multi-mutex constructor
//   https://en.cppreference.com/w/cpp/thread/lock
// - C++ Core Guidelines CP.21 — acquire multiple mutexes with
//   std::lock/std::scoped_lock, the direct fix for this problem
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp21-use-stdlock-or-stdscoped_lock-to-acquire-multiple-mutexes
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.3 —
//   deadlock avoidance: lock ordering and lock hierarchies
// =============================================================================
