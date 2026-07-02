#include <cassert>
#include <cstdio>
#include <mutex>
#include <thread>
#include <vector>

/*
Solution -- Day 4: recursive_mutex and Lock Granularity.
RecursiveAccount::deposit locks a recursive_mutex, mutates, then calls
log_balance() which re-locks on the same thread (a plain mutex would self-
deadlock). StripedCounters::bump locks only the key's stripe, so different
stripes proceed in parallel. Standalone: prints "All tests passed."
*/


namespace curriculum {

class RecursiveAccount {
public:
    void deposit(long long amt) {
        std::lock_guard<std::recursive_mutex> lk(mu_);
        balance_ += amt;
        log_balance();  // re-locks mu_ on this same thread -- OK, recursive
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

class StripedCounters {
public:
    explicit StripedCounters(int slots)
        : locks_(kStripes), counts_(slots, 0) {}
    void bump(int key) {
        int s = key % kStripes;                         // shard the key
        std::lock_guard<std::mutex> lk(locks_[s]);      // only this stripe's lock
        ++counts_[key];
    }
    long long total() const {
        long long s = 0; for (auto c : counts_) s += c; return s;
    }
private:
    static constexpr int kStripes = 16;
    std::vector<std::mutex> locks_;
    std::vector<long long> counts_;
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    RecursiveAccount acct;
    acct.deposit(100);
    acct.deposit(50);
    assert(acct.balance() == 150);
    assert(acct.last_logged() == 150);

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
