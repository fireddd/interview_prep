#include <array>
#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Solution - Day 7: Deadlocks (safe multi-mutex locking)
======================================================
Complete reference for exercise_day_07.cpp. Standalone: compiles, runs, and
prints "All tests passed."

transfer() locks both account mutexes with std::scoped_lock, which acquires them
with a try-and-back-off algorithm and never holds one while blocking on another
-- so opposite-direction transfers (A->B vs B->A) cannot form a lock-order
inversion, hence no deadlock. Both balances update under both locks, so the total
across all accounts is conserved.
*/


namespace curriculum {

struct BankAccount {
    std::mutex mu;
    long long balance = 0;
};

void transfer(BankAccount& from, BankAccount& to, long long amt) {
    std::scoped_lock lk(from.mu, to.mu);   // both mutexes, deadlock-free
    from.balance -= amt;
    to.balance += amt;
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
    {
        constexpr int kAccounts = 4;
        constexpr int kIters = 100000;
        std::array<BankAccount, kAccounts> accts;
        for (auto& a : accts) a.balance = 1000;
        const long long initial_total = kAccounts * 1000LL;

        std::vector<std::thread> ts;
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[0], accts[1], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[1], accts[0], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[2], accts[3], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[3], accts[2], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[0], accts[3], 1); });
        ts.emplace_back([&] { for (int i = 0; i < kIters; ++i) transfer(accts[3], accts[0], 1); });
        for (auto& t : ts) t.join();

        long long total = 0;
        for (auto& a : accts) total += a.balance;
        assert(total == initial_total);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
