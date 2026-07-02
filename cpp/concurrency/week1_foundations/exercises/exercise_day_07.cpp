#include <array>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Exercise - Day 7: Deadlocks (safe multi-mutex locking)
======================================================

Problem:
    Implement transfer(from, to, amt) in namespace curriculum. It moves `amt`
    from one BankAccount to another. Each account has its OWN mutex, so a transfer
    must lock BOTH accounts to keep the pair consistent. The danger: if one thread
    transfers A->B (locks A then B) while another transfers B->A (locks B then A),
    a naive "lock from, then lock to" deadlocks (a lock-order inversion).

    Fill in the ONE core marked // TODO(you): acquire BOTH account mutexes safely
    with std::scoped_lock (which uses a deadlock-avoidance algorithm and never
    holds one while blocking on the other), then apply the transfer:
        from.balance -= amt;  to.balance += amt;

    The tests() harness below fails until transfer actually moves money, and the
    concurrent test only completes (no hang) once the locking is deadlock-free.
    Do NOT peek at solutions/solution_day_07.cpp until you've tried.

Quiz:
Q1: What are the four Coffman conditions, and which is cheapest to break?
A1: mutual exclusion, hold-and-wait, no preemption, circular wait -- all four
    must hold for deadlock. Circular wait is cheapest to break, via a consistent
    global lock order.

Q2: How does std::scoped_lock(m1, m2) avoid deadlock regardless of argument order?
A2: It uses std::lock's try-and-back-off algorithm: it never holds one mutex while
    blocking on another, so no lock-order inversion (hence no cycle) can form.

Q3: Why does the concurrent test check that total balance is CONSERVED?
A3: A correct transfer is atomic w.r.t. the pair (both sides update under both
    locks), so the sum across all accounts is invariant; a lost/torn update from
    missing locks would break it.
*/


namespace curriculum {

struct BankAccount {
    std::mutex mu;
    long long balance = 0;
};

// Move `amt` from `from` to `to`, locking BOTH accounts safely.
void transfer(BankAccount& from, BankAccount& to, long long amt) {
    // TODO(you): lock BOTH from.mu and to.mu with std::scoped_lock (deadlock-
    // free), then do:  from.balance -= amt;  to.balance += amt;
    (void)from; (void)to; (void)amt;   // remove once implemented
}

}  // namespace curriculum


static void tests() {
    using curriculum::BankAccount;
    using curriculum::transfer;

    // 1) A single transfer must actually move the money (deterministic).
    {
        BankAccount a, b;
        a.balance = 1000;
        b.balance = 1000;
        transfer(a, b, 100);
        assert(a.balance == 900);
        assert(b.balance == 1100);
    }

    // 2) Many threads transfer between accounts in OPPOSITE directions at once.
    //    With deadlock-free locking this completes (no hang) and the total
    //    balance is conserved.
    {
        constexpr int kAccounts = 4;
        constexpr int kIters = 100000;
        std::array<BankAccount, kAccounts> accts;
        for (auto& a : accts) a.balance = 1000;
        const long long initial_total = kAccounts * 1000LL;

        std::vector<std::thread> ts;
        // Opposite-order pairs across threads -> the classic inversion that
        // std::scoped_lock defuses.
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[0], accts[1], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[1], accts[0], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[2], accts[3], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[3], accts[2], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[0], accts[3], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[3], accts[0], 1); });
        for (auto& t : ts) t.join();

        long long total = 0;
        for (auto& a : accts) total += a.balance;
        assert(total == initial_total);   // conservation across all accounts
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
