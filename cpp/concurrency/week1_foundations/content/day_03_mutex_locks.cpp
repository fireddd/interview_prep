#include <chrono>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Day 3: Mutexes and RAII Locks -- Fixing the Data Race
=====================================================

Day 1 raced a counter and lost updates because `counter = counter + 1` is three
steps (load, add, store) that can interleave. Day 3 is the standard fix: a MUTEX
("MUTual EXclusion"). A `std::mutex` is a lock that at most one thread can hold
at a time. The stretch of code between acquiring and releasing it is a CRITICAL
SECTION: only one thread executes it at once, so a read-modify-write inside it
runs to completion before any other thread can start its own -- no lost updates.

The invariant/primitive discipline you must state out loud in interviews: "the
counter's invariant is 'every increment is applied exactly once'; the primitive
that protects it is a std::mutex, and every access to the counter happens while
that mutex is held." A datum protected by a mutex you sometimes forget to take
is not protected at all.

You almost never call `mu.lock()` / `mu.unlock()` by hand, because any early
return, break, or thrown exception between them leaks the lock forever (a
deadlock). Instead you use RAII (Resource Acquisition Is Initialization): a guard
object locks in its constructor and unlocks in its destructor, so the unlock is
automatic on EVERY exit path, including exceptions. The three you need:

  - std::lock_guard   -- simplest: lock now, unlock at scope end. No flexibility.
  - std::unique_lock  -- movable, can unlock/relock early, works with condition
                         variables and deferred/timed locking. Slightly heavier.
  - std::scoped_lock  -- locks ONE OR MORE mutexes at once, deadlock-free (Day 7).

This is the exception-safety guarantee interviewers probe: a lock_guard releases
the mutex even if the critical section throws, so you can't strand the lock.

Two more mutex tools shown today:
  - try_lock(): take the lock only if it's free right now; otherwise return false
    and do something else instead of blocking.
  - std::timed_mutex + try_lock_for(): block for at most a timeout, then give up.

Cost note (HFT angle): holding a mutex serializes threads, so keep critical
sections SHORT. Do expensive work (parsing, formatting, computing) OUTSIDE the
lock; only the shared-state update goes inside.

What you will be able to do after this lesson:
    - Protect a shared counter with a mutex and get the exact expected total.
    - Choose lock_guard vs unique_lock vs scoped_lock for a situation.
    - Use try_lock and a timed mutex to avoid blocking forever.
    - Explain the exception-safety guarantee RAII locking gives you.

Interview checkpoints:
    - "What is RAII locking and why prefer lock_guard over manual lock/unlock?"
    - "lock_guard vs unique_lock -- when do you actually need unique_lock?"
    - "Why does holding a lock across expensive work kill throughput?"
*/


namespace curriculum {

// A counter whose invariant ("every increment applied exactly once") is
// protected by mu_. Rule: touch value_ ONLY while holding mu_.
class Counter {
public:
    void increment() {
        std::lock_guard<std::mutex> lk(mu_);  // lock; auto-unlock at scope end
        ++value_;                             // critical section (one line)
    }
    long long get() const {
        std::lock_guard<std::mutex> lk(mu_);
        return value_;
    }
private:
    mutable std::mutex mu_;   // mutable: get() is const but must still lock
    long long value_ = 0;
};

// --- Demo 1: mutex fixes the racy counter ------------------------------------
void demo_fix_racy_counter() {
    std::cout << "Demo 1: mutex-protected counter (fixes Day 1's race)\n";
    constexpr int kThreads = 4, kPer = 10000;
    Counter c;
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t)
        ts.emplace_back([&c] { for (int i = 0; i < kPer; ++i) c.increment(); });
    for (auto& t : ts) t.join();
    const long long expected = static_cast<long long>(kThreads) * kPer;
    std::cout << "  expected=" << expected << " actual=" << c.get()
              << (c.get() == expected ? "  <- correct, every run\n" : "  BUG\n");
}

// --- Demo 2: RAII releases the lock even when the body throws -----------------
// If we hand-locked and the body threw, we'd never unlock and the next taker
// would deadlock. lock_guard's destructor runs during stack unwinding, so the
// mutex is free again after the catch -- we prove it by locking it once more.
void demo_raii_exception_safety() {
    std::cout << "Demo 2: RAII lock releases on the exception path\n";
    std::mutex mu;
    try {
        std::lock_guard<std::mutex> lk(mu);
        std::cout << "  locked; now throwing inside the critical section...\n";
        throw std::runtime_error("boom");
    } catch (const std::exception& e) {
        std::cout << "  caught: " << e.what() << " (stack unwound -> lock released)\n";
    }
    // If the lock had leaked, this try_lock would fail. It succeeds -> released.
    bool reacquired = mu.try_lock();
    std::cout << "  mutex free after the throw? " << std::boolalpha << reacquired << '\n';
    if (reacquired) mu.unlock();
}

// --- Demo 3: unique_lock's extra flexibility ---------------------------------
// unique_lock can unlock EARLY so the expensive part runs without the lock held.
// Here we read shared state under the lock, unlock, then do slow work -- keeping
// the critical section tiny. lock_guard can't do this (no manual unlock).
void demo_unique_lock_shrink_critical_section() {
    std::cout << "Demo 3: unique_lock to shrink the critical section\n";
    std::mutex mu;
    int shared_input = 21;
    std::unique_lock<std::mutex> lk(mu);   // lock to read shared state
    int snapshot = shared_input;           // grab what we need...
    lk.unlock();                           // ...then RELEASE before slow work
    long long expensive = 0;               // "expensive" work done lock-free
    for (int i = 0; i < snapshot; ++i) expensive += i;
    std::cout << "  read under lock, computed " << expensive
              << " AFTER unlocking (lock held for only the read)\n";
}

// --- Demo 4: try_lock -- do something else instead of blocking ---------------
void demo_try_lock() {
    std::cout << "Demo 4: try_lock (non-blocking acquire)\n";
    std::mutex mu;
    mu.lock();  // pretend another thread holds it
    if (mu.try_lock()) {
        std::cout << "  BUG: try_lock should have failed\n";
        mu.unlock();
    } else {
        std::cout << "  try_lock on a held mutex returned false -> we skip work "
                     "instead of blocking\n";
    }
    mu.unlock();
    if (mu.try_lock()) {  // now it's free
        std::cout << "  try_lock on a free mutex returned true -> we take it\n";
        mu.unlock();
    }
}

// --- Demo 5: timed mutex -- block, but only for a bounded time ----------------
void demo_timed_mutex() {
    std::cout << "Demo 5: std::timed_mutex with try_lock_for\n";
    std::timed_mutex tmu;
    tmu.lock();  // held by "us"; a helper thread will fail to get it in time
    std::thread other([&tmu] {
        auto start = std::chrono::steady_clock::now();
        bool got = tmu.try_lock_for(20ms);   // wait up to 20ms, then give up
        auto waited = std::chrono::steady_clock::now() - start;
        auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(waited).count();
        std::cout << "  helper waited ~" << ms << "ms then "
                  << (got ? "acquired" : "gave up (timed out)") << "\n";
        if (got) tmu.unlock();
    });
    other.join();
    tmu.unlock();
}

}  // namespace curriculum


int main() {
    std::cout << "Day 3: Mutexes and RAII Locks\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_fix_racy_counter();
    std::cout << '\n';
    curriculum::demo_raii_exception_safety();
    std::cout << '\n';
    curriculum::demo_unique_lock_shrink_critical_section();
    std::cout << '\n';
    curriculum::demo_try_lock();
    std::cout << '\n';
    curriculum::demo_timed_mutex();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A std::mutex serializes its critical section: at most one thread\n"
        "     inside, so read-modify-write can't interleave. State the invariant\n"
        "     and the mutex that guards it -- and lock on EVERY access.\n"
        "  2. Use RAII guards, never hand lock()/unlock(): the destructor unlocks\n"
        "     on every path, including exceptions (the exception-safety guarantee).\n"
        "  3. lock_guard = simplest; unique_lock = movable, early unlock, works\n"
        "     with condition variables; scoped_lock = many mutexes, deadlock-free.\n"
        "  4. try_lock / timed_mutex.try_lock_for let you avoid blocking forever.\n"
        "  5. Keep critical sections short: do expensive work OUTSIDE the lock,\n"
        "     only the shared-state update goes inside.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::mutex — lock/unlock/try_lock semantics and the
//   guarantee that only one thread holds it at a time
//   https://en.cppreference.com/w/cpp/thread/mutex
// - cppreference: std::lock_guard — the simplest RAII wrapper: locks on
//   construction, unlocks on scope exit
//   https://en.cppreference.com/w/cpp/thread/lock_guard
// - C++ Core Guidelines CP.20 — use RAII, never plain lock()/unlock(),
//   so an exception can never leave a mutex locked
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp20-use-raii-never-plain-lockunlock
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.3 —
//   protecting shared data with mutexes and lock_guard
// =============================================================================
