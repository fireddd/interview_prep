#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Exercise -- Day 4: recursive_mutex and Lock Granularity
=======================================================

Problem:
    Two ideas from the lesson, one stub each, in namespace curriculum:

    1. RecursiveAccount::deposit(amt)  [re-entrant locking]
         deposit() must lock mu_ (a std::recursive_mutex), add amt to balance_,
         then call the private log_balance() -- which ALSO locks mu_ on the SAME
         thread. A plain std::mutex would self-deadlock there; recursive_mutex
         counts ownership and permits the re-lock. Implement deposit() so this
         nested locking works. (balance(), last_logged(), log_balance() are done.)

    2. StripedCounters::bump(key)      [fine-grained / lock striping]
         Instead of one big lock, keys are sharded across kStripes independent
         mutexes so updates to different stripes run in parallel. Implement bump:
         pick the stripe s = key % kStripes, lock ONLY locks_[s], then ++counts_[key].

    The tests() harness fails until both are correct. Do NOT peek at
    solutions/solution_day_04.cpp until you've tried.

Quiz:
Q1: When does a plain std::mutex self-deadlock, and how does recursive_mutex help?
A1: when a thread holding it tries to lock it again (e.g. a locked method calls a
    locked method); it waits for a lock only it can release. recursive_mutex keeps
    an ownership count and only truly frees when the count returns to zero.

Q2: recursive_mutex makes nested locking WORK -- why is needing it a design smell?
A2: it usually means public-locks and internal-helper-locks aren't separated; the
    clean fix is a public method that locks once and calls a private *_locked
    helper that assumes the lock is held -- no recursion, ownership stays obvious.

Q3: Why can striped bump()s on different keys proceed in parallel?
A3: each key maps to one stripe with its own mutex; threads touching different
    stripes never contend, so only same-stripe collisions serialize (more
    throughput than one coarse lock -- until lock/cache-coherence overhead wins).
*/


namespace curriculum {

// Re-entrant locking: deposit() locks, then log_balance() re-locks on the same
// thread. recursive_mutex permits it; a plain mutex would self-deadlock.
class RecursiveAccount {
public:
    void deposit(long long amt) {
        // TODO(you): lock mu_ (std::lock_guard<std::recursive_mutex>), do
        // balance_ += amt, then call log_balance() (which re-locks mu_).
        (void)amt;  // stub does nothing -> balances stay 0 and tests fail
    }
    long long balance() {
        std::lock_guard<std::recursive_mutex> lk(mu_);
        return balance_;
    }
    long long last_logged() {
        std::lock_guard<std::recursive_mutex> lk(mu_);
        return last_logged_;
    }
private:
    void log_balance() {
        std::lock_guard<std::recursive_mutex> lk(mu_);  // 2nd lock, same thread
        last_logged_ = balance_;
    }
    std::recursive_mutex mu_;
    long long balance_ = 0;
    long long last_logged_ = 0;
};

// Lock striping: one mutex per stripe, keys sharded across them.
class StripedCounters {
public:
    explicit StripedCounters(int slots)
        : locks_(kStripes), counts_(slots, 0) {}
    void bump(int key) {
        // TODO(you): s = key % kStripes; lock ONLY locks_[s]; then ++counts_[key].
        (void)key;  // stub does nothing -> total stays 0 and tests fail
    }
    long long total() const {
        long long s = 0; for (auto c : counts_) s += c; return s;
    }
private:
    static constexpr int kStripes = 16;
    // vector<mutex> can't be resized (mutex is non-movable); size it once here.
    std::vector<std::mutex> locks_;
    std::vector<long long> counts_;
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // 1) recursive_mutex: nested locking runs and stays consistent.
    RecursiveAccount acct;
    acct.deposit(100);          // deposit locks, then log_balance re-locks
    acct.deposit(50);
    assert(acct.balance() == 150);
    assert(acct.last_logged() == 150);  // log_balance ran under the nested lock

    // 2) striped counters: every bump is counted, under contention.
    constexpr int kSlots = 256, kThreads = 8, kPer = 20000;
    StripedCounters sc(kSlots);
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t)
        ts.emplace_back([&sc] {
            for (int i = 0; i < kPer; ++i) sc.bump((i * 2654435761u) % kSlots);
        });
    for (auto& th : ts) th.join();
    assert(sc.total() == static_cast<long long>(kThreads) * kPer);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
