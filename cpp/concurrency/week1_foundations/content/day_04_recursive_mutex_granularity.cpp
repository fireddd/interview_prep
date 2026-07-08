#include <chrono>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Day 4: recursive_mutex and Lock Granularity
===========================================

A plain std::mutex is NOT re-entrant: if a thread that already holds it tries to
lock it again, it deadlocks against ITSELF (it waits for a lock only it can
release). This bites when a locked method calls another locked method on the
same object:

    void withdraw() { lock(mu_); ...; audit(); }   // still holding mu_
    void audit()    { lock(mu_); ... }             // self-deadlock!

std::recursive_mutex allows the SAME thread to lock it multiple times; it keeps
an ownership count and only truly releases when the count returns to zero. It
makes the code above run. But reach for it reluctantly: needing recursion into
your own locks is usually a DESIGN SMELL. It means your public method (which
locks) and your internal helper (which also locks) aren't separated. The clean
fix is to split into a public function that locks once and calls a private
"_locked" helper that assumes the lock is already held -- no recursion, and the
invariant "who holds the lock" stays obvious. We show both.

The bigger topic is LOCK GRANULARITY -- how much data one lock protects.

  - COARSE-GRAINED: one big lock around the whole structure. Simple and correct,
    but every operation serializes on that one lock, so under contention threads
    spend their time waiting, not working.
  - FINE-GRAINED (e.g. LOCK STRIPING): many small locks, each protecting a slice
    (a "stripe") of the data. Operations on different slices proceed in parallel.
    More throughput under contention -- at the cost of complexity, more memory,
    and the risk of deadlock if you ever need two stripes at once (Day 7).

There's a real ceiling: fine-grained locking stops helping once lock overhead
and cache-coherence traffic dominate, or when the workload naturally collides on
the same stripe anyway. The demo TIMES coarse vs striped under heavy contention
so you see the speedup as a number, not a claim.

(The deep hardware "why" -- false sharing, cache lines, MESI -- is the subject of
the interview questions tagged Day 4; the timing here is the observable effect.)

What you will be able to do after this lesson:
    - Explain when recursive_mutex is needed and why it's usually avoidable.
    - Refactor self-recursive locking into a public/_locked helper split.
    - Contrast coarse vs fine-grained (striped) locking and measure the win.
    - Say where fine-grained locking stops helping.

Interview checkpoints:
    - "mutex vs recursive_mutex -- give a case where a plain mutex self-deadlocks."
    - "Coarse locking vs lock striping -- when does fine-grained stop helping?"
*/


namespace curriculum {

// --- Demo 1: recursive_mutex lets a locked method call a locked method --------
// BankAccount::transfer_and_log locks, then calls balance() which also locks.
// With std::mutex that is a self-deadlock; recursive_mutex counts the ownership
// and permits it. (We show the preferred non-recursive design in Demo 2.)
class RecursiveAccount {
public:
    void deposit(long long amt) {
        std::lock_guard<std::recursive_mutex> lk(mu_);
        balance_ += amt;
        log_balance();  // <-- calls another method that ALSO locks mu_
    }
    long long balance() {
        std::lock_guard<std::recursive_mutex> lk(mu_);  // re-lock by same thread
        return balance_;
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

void demo_recursive_mutex() {
    std::cout << "Demo 1: recursive_mutex allows same-thread re-locking\n";
    RecursiveAccount acct;
    acct.deposit(100);           // deposit locks, then log_balance re-locks
    acct.deposit(50);
    std::cout << "  balance after nested-locking deposits = " << acct.balance()
              << " (a plain std::mutex would have self-deadlocked here)\n";
}

// --- Demo 2: the preferred design -- public locks, _locked helper assumes lock
// No recursion needed. The public method takes the lock exactly once; internal
// work goes through helpers named *_locked that DOCUMENT "caller holds mu_".
class PlainAccount {
public:
    void deposit(long long amt) {
        std::lock_guard<std::mutex> lk(mu_);  // locked exactly once
        deposit_locked(amt);                  // helper assumes the lock is held
    }
    long long balance() {
        std::lock_guard<std::mutex> lk(mu_);
        return balance_;
    }
private:
    void deposit_locked(long long amt) {      // PRECONDITION: mu_ is held
        balance_ += amt;
        last_logged_ = balance_;              // no re-lock -> plain mutex is fine
    }
    std::mutex mu_;
    long long balance_ = 0;
    long long last_logged_ = 0;
};

void demo_no_recursion_needed() {
    std::cout << "Demo 2: public/_locked split -- a plain mutex, no recursion\n";
    PlainAccount acct;
    acct.deposit(100);
    acct.deposit(50);
    std::cout << "  balance = " << acct.balance()
              << " (same result, clearer ownership, cheaper mutex)\n";
}

// --- Demo 3: coarse vs fine-grained (striped) locking, TIMED ------------------
// Both maps accumulate the same counts under heavy contention. Coarse uses one
// mutex for the whole table; Striped shards keys across N independent locks so
// threads hitting different shards never wait on each other.

// A little deterministic work to simulate the real per-update cost (e.g. rebuild
// an aggregate). Kept inside the critical section on purpose: it is exactly the
// work that a coarse lock serializes and a striped lock parallelizes.
inline long long busy_work(int seed) {
    long long x = seed;
    for (int k = 0; k < 60; ++k) x = x * 6364136223846793005LL + 1442695040888963407LL;
    return x;
}

class CoarseCounters {
public:
    explicit CoarseCounters(int slots) : counts_(slots, 0) {}
    void bump(int key) {
        std::lock_guard<std::mutex> lk(mu_);          // ONE lock for everything
        ++counts_[key];                               // true count (correctness)
        sink_ += busy_work(key);                      // work done under the lock
    }
    long long total() const {
        long long s = 0; for (auto c : counts_) s += c; return s;
    }
    long long sink() const { return sink_; }          // keeps busy_work alive
private:
    mutable std::mutex mu_;
    std::vector<long long> counts_;
    long long sink_ = 0;
};

class StripedCounters {
public:
    explicit StripedCounters(int slots)
        : locks_(kStripes), counts_(slots, 0), sinks_(kStripes, 0) {}
    void bump(int key) {
        // Each key maps to one stripe; only that stripe's lock is taken, so
        // updates to keys in different stripes run in parallel.
        int s = key % kStripes;
        std::lock_guard<std::mutex> lk(locks_[s]);
        ++counts_[key];
        sinks_[s] += busy_work(key);                  // same work, per-stripe lock
    }
    long long total() const {
        long long s = 0; for (auto c : counts_) s += c; return s;
    }
    long long sink() const {
        long long s = 0; for (auto v : sinks_) s += v; return s;
    }
private:
    static constexpr int kStripes = 16;
    // vector<mutex> can't be resized (mutex is non-movable); size it once here.
    std::vector<std::mutex> locks_;
    std::vector<long long> counts_;
    std::vector<long long> sinks_;
};

template <class Map>
long long time_ms(Map& m, int slots) {
    constexpr int kThreads = 8, kOps = 200000;
    auto start = std::chrono::steady_clock::now();
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t) {
        ts.emplace_back([&m, slots] {
            // Spread keys across all slots so striping can actually parallelize.
            for (int i = 0; i < kOps; ++i) m.bump((i * 2654435761u) % slots);
        });
    }
    for (auto& th : ts) th.join();
    auto dur = std::chrono::steady_clock::now() - start;
    return std::chrono::duration_cast<std::chrono::milliseconds>(dur).count();
}

void demo_granularity_timing() {
    std::cout << "Demo 3: coarse vs striped locking under 8-thread contention\n";
    constexpr int kSlots = 256;
    CoarseCounters coarse(kSlots);
    StripedCounters striped(kSlots);

    long long coarse_ms = time_ms(coarse, kSlots);
    long long striped_ms = time_ms(striped, kSlots);

    // Reference sink() so the under-lock work can't be optimized away.
    std::cout << "  coarse (1 lock)   : " << coarse_ms << " ms, total="
              << coarse.total() << " (chk " << (coarse.sink() & 0xffff) << ")\n";
    std::cout << "  striped (16 locks): " << striped_ms << " ms, total="
              << striped.total() << " (chk " << (striped.sink() & 0xffff) << ")\n";
    std::cout << "  -> striping cut contention "
              << (striped_ms < coarse_ms ? "and ran faster" : "but not here")
              << ". Past ~one stripe per core the gains flatten as lock overhead\n"
                 "     and cache-coherence traffic take over.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 4: recursive_mutex and Lock Granularity\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_recursive_mutex();
    std::cout << '\n';
    curriculum::demo_no_recursion_needed();
    std::cout << '\n';
    curriculum::demo_granularity_timing();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. std::mutex is not re-entrant: locking it twice on one thread self-\n"
        "     deadlocks. recursive_mutex counts ownership and permits re-locking.\n"
        "  2. Needing recursion is usually a design smell. Prefer a public method\n"
        "     that locks once and calls a private *_locked helper.\n"
        "  3. Coarse locking (one big lock) is simple but serializes everything.\n"
        "  4. Fine-grained / striped locking (many small locks) lets operations on\n"
        "     different slices run in parallel -- measurably faster under load.\n"
        "  5. Fine-grained locking stops helping once lock overhead and cache-\n"
        "     coherence traffic dominate, or the workload collides on one stripe.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::recursive_mutex — a mutex the same thread may
//   relock, and why you rarely actually want one
//   https://en.cppreference.com/w/cpp/thread/recursive_mutex
// - cppreference: std::unique_lock — a movable, deferrable lock that
//   supports lock/unlock cycles for fine-grained critical sections
//   https://en.cppreference.com/w/cpp/thread/unique_lock
// - C++ Core Guidelines CP.22 — never call unknown code (a callback,
//   virtual, or std::function) while holding a lock
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp22-never-call-unknown-code-while-holding-a-lock-eg-a-callback
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.3 —
//   choosing lock granularity to balance safety against contention
// =============================================================================
