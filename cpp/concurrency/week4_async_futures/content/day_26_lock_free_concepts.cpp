#include <atomic>
#include <iostream>
#include <string>
#include <thread>
#include <vector>

/*
Day 26: Lock-Free Concepts -- Atomics, CAS, and Progress Guarantees
===================================================================

Until now, "make this safe under threads" has meant "wrap it in a mutex." A
mutex is a *lock*: a thread that holds it makes every other thread that wants it
wait. That is simple and correct, but it has a dark side. If the thread holding
the lock is descheduled by the OS (or, worse, crashes) while inside the critical
section, everyone else is stuck. In a low-latency system -- an HFT order book, a
market-data feed handler -- one unlucky context switch on the lock holder adds
microseconds of tail latency to every other thread. Lock-free programming is the
craft of coordinating threads *without* a lock, using hardware atomic
instructions directly, so that no single stalled thread can freeze the others.

The atom of that craft is CAS -- compare-and-swap. CAS means: "atomically, if
this memory location still holds the value X I last read, replace it with Y and
tell me it worked; otherwise DON'T write, and hand me back the value that's
actually there now." In C++ this is `std::atomic<T>::compare_exchange_*`. It is
one indivisible hardware step (LOCK CMPXCHG on x86, an LL/SC pair on ARM), so no
other thread can sneak a write in between the compare and the swap. Almost every
lock-free algorithm is a *CAS retry loop*: read the current value, compute the
new value you want, try to CAS it in, and if someone beat you to it, loop and
try again with the fresh value they handed you.

That retry loop forces us to be precise about a word interviewers love:
"progress." There are four guarantees, from weakest to strongest.
  - BLOCKING: a stalled thread can block others indefinitely (a plain mutex).
  - OBSTRUCTION-FREE: a thread finishes if it eventually gets to run alone long
    enough (weakest non-blocking guarantee; livelock is still possible).
  - LOCK-FREE: the SYSTEM always makes progress -- at any moment, at least one
    thread is guaranteed to complete its operation in a bounded number of steps.
    Individual threads may starve (keep losing the CAS and retrying forever), but
    the whole never stalls. A CAS retry loop is lock-free: whenever your CAS
    fails, it's because some OTHER thread's CAS succeeded -- so the system moved.
  - WAIT-FREE: EVERY thread completes in a bounded number of its own steps,
    regardless of what other threads do. No starvation, ever. This is the
    strongest and the hardest to build. `fetch_add` is wait-free; a CAS loop is
    not, because one thread can lose the race arbitrarily many times.

This is why an atomic counter has two implementations. `fetch_add(1)` is a single
wait-free hardware instruction -- use it whenever the operation is a plain
read-modify-write the hardware supports directly. A CAS loop is the fallback for
when the new value depends on the old in a way `fetch_add` can't express (e.g.
"increment only if even", or updating a pointer in a linked structure). Same
final count, different guarantee: fetch_add can never starve a thread, the CAS
loop can. The tools here -- CAS, acquire/release ordering, and a hand-built
spinlock -- are the foundation for week 6's hazard pointers and lock-free stacks.

What you will be able to do after this lesson:
    - Explain compare-and-swap precisely and write a correct CAS retry loop.
    - Increment an atomic two ways (fetch_add vs CAS) and say when each is right.
    - Define blocking / obstruction-free / lock-free / wait-free without hedging.
    - Explain why a CAS loop is lock-free but not wait-free.
    - Choose compare_exchange_weak vs strong and justify it.
    - Build a spinlock from atomic_flag with correct acquire/release ordering,
      and show it fixes a data race a mutex-less counter would suffer.

Interview checkpoints:
    - "What does compare_exchange_weak return, and what does it write on failure?"
    - "Why is a CAS retry loop lock-free but not wait-free? Which thread starves?"
    - "weak vs strong compare_exchange -- when do you use each and why?"
    - "Why acquire on lock() and release on unlock() in a spinlock?"
    - "Give an operation where fetch_add works and one where you need a CAS loop."
*/


namespace curriculum {

// Note: every print below runs single-threaded -- before a batch of worker
// threads is spawned or after they are joined -- so no cout synchronization is
// needed here. When you DO need to print from inside a live thread, use a small
// mutex-guarded helper (std::osyncstream is not reliable on this libc++).

// --- Demo 1: what compare_exchange actually does, step by step -----------------
// We drive CAS by hand in a single thread so the semantics are unambiguous:
// on success it writes 'desired' and returns true; on failure it writes the
// CURRENT value back into 'expected' (our variable) and returns false.
void demo_cas_semantics() {
    std::cout << "Demo 1: compare_exchange semantics (single-threaded, explicit)\n";
    std::atomic<int> value{10};

    int expected = 10;                 // "I believe value is 10"
    bool ok = value.compare_exchange_strong(expected, 20);
    std::cout << "  CAS(expected=10 -> 20): success=" << std::boolalpha << ok
              << ", value=" << value.load() << ", expected now=" << expected
              << "  (matched, so it swapped)\n";

    expected = 10;                     // stale belief: value is really 20 now
    ok = value.compare_exchange_strong(expected, 99);
    std::cout << "  CAS(expected=10 -> 99): success=" << ok
              << ", value=" << value.load() << ", expected now=" << expected
              << "  (mismatch: no write; expected reloaded to the real value)\n";
    std::cout << "  Lesson: on failure CAS refreshes 'expected' for you, so a\n"
                 "  retry loop needs no separate reload -- just loop again.\n";
}

// --- Demo 2: atomic counter two ways -- fetch_add vs a CAS retry loop ----------
// Both produce the same total. fetch_add is a single wait-free instruction. The
// CAS loop shows the general pattern you must fall back to when the new value is
// a nontrivial function of the old (here we keep it a plain +1 to compare fairly).
int cas_increment_loop(std::atomic<int>& counter) {
    // relaxed load: we impose no ordering on other data here; the CAS will
    // re-read and re-check atomically anyway. This counter guards no other
    // memory, so relaxed is sufficient and cheapest.
    int old = counter.load(std::memory_order_relaxed);
    // weak may fail SPURIOUSLY (report failure even when the compare matched) on
    // LL/SC machines like ARM, but it's cheaper; in a loop a spurious failure
    // just costs one extra iteration, so weak is the right choice inside a loop.
    while (!counter.compare_exchange_weak(old, old + 1,
                                          std::memory_order_relaxed,
                                          std::memory_order_relaxed)) {
        // 'old' was refreshed to the current value; loop and retry.
    }
    return old + 1;
}

void demo_counter_two_ways() {
    std::cout << "\nDemo 2: atomic counter -- fetch_add (wait-free) vs CAS loop\n";
    constexpr int kThreads = 8, kIters = 50000;
    const int expected = kThreads * kIters;

    {
        std::atomic<int> counter{0};
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kIters; ++i)
                    counter.fetch_add(1, std::memory_order_relaxed);
            });
        for (auto& th : ts) th.join();
        std::cout << "  fetch_add:  expected=" << expected
                  << " actual=" << counter.load()
                  << (counter.load() == expected ? "  OK\n" : "  MISMATCH\n");
    }
    {
        std::atomic<int> counter{0};
        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t)
            ts.emplace_back([&] {
                for (int i = 0; i < kIters; ++i) cas_increment_loop(counter);
            });
        for (auto& th : ts) th.join();
        std::cout << "  CAS loop:   expected=" << expected
                  << " actual=" << counter.load()
                  << (counter.load() == expected ? "  OK\n" : "  MISMATCH\n");
    }
    std::cout << "  Same total. fetch_add can never starve a thread (wait-free);\n"
                 "  the CAS loop is only lock-free -- an unlucky thread can retry\n"
                 "  many times, though the system as a whole always advances.\n";
}

// --- Demo 3: a NON-ATOMIC read-modify-write loses updates -----------------------
// Subtle but crucial: making each ACCESS atomic is NOT enough. Here every load
// and store is a std::atomic op (so there is no undefined-behavior data race --
// ThreadSanitizer stays quiet), yet the increment as a WHOLE is three separate
// steps: load, add, store. Two threads can both load the same old value and both
// store old+1, so one increment vanishes. This is exactly the gap that fetch_add
// (one indivisible RMW) and the spinlock (mutual exclusion) close.
void demo_nonatomic_rmw_loses_updates() {
    std::cout << "\nDemo 3: non-atomic read-modify-write (atomic per access, not"
                 " as a whole)\n";
    constexpr int kThreads = 8, kIters = 50000;
    const long expected = static_cast<long>(kThreads) * kIters;

    std::atomic<long> counter{0};
    // A start gate so every worker enters its loop at the same instant; without
    // it the tiny per-thread work often finishes before the next thread starts,
    // and you never see the contention. arrived/go are atomics (TSan-clean).
    std::atomic<int> arrived{0};
    std::atomic<bool> go{false};
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t)
        ts.emplace_back([&] {
            arrived.fetch_add(1, std::memory_order_relaxed);
            while (!go.load(std::memory_order_acquire)) { /* spin to the gate */ }
            for (int i = 0; i < kIters; ++i) {
                long old = counter.load(std::memory_order_relaxed);   // step 1
                counter.store(old + 1, std::memory_order_relaxed);    // step 3
                // ...between the two, another thread can load the same 'old'.
            }
        });
    while (arrived.load(std::memory_order_relaxed) < kThreads) { /* wait */ }
    go.store(true, std::memory_order_release);  // release the herd together
    for (auto& th : ts) th.join();
    std::cout << "  expected=" << expected << " actual=" << counter.load()
              << (counter.load() == expected
                      ? "  (unlucky-clean this run; rerun to see loss)\n"
                      : "  <-- lost updates: the RMW was not atomic as a unit\n");
}

// --- Demo 4: a lock-free-primitive spinlock from atomic_flag, and the race fixed
// A spinlock is mutual exclusion built by busy-waiting on an atomic instead of
// sleeping. atomic_flag is the only type the standard guarantees is lock-free.
// test_and_set atomically sets the flag true and returns its PREVIOUS value: if
// it returns false, we just acquired the lock; if true, someone else holds it.
class Spinlock {
public:
    void lock() {
        // ACQUIRE on success: everything the previous holder wrote before its
        // release-unlock becomes visible to us. We spin while test_and_set
        // returns true (already held). Inside, we read-only spin with a relaxed
        // test to avoid hammering the cache line, then re-try the real acquire.
        while (flag_.test_and_set(std::memory_order_acquire)) {
            while (flag_.test(std::memory_order_relaxed)) {
                // busy-wait read-only until the flag looks free, then re-try t&s
            }
        }
    }
    void unlock() {
        // RELEASE: all writes we did in the critical section happen-before the
        // next lock()'s acquire, so the next holder sees a consistent view.
        // acquire on lock() + release on unlock() = the happens-before edge that
        // makes the critical section a true barrier in both directions.
        flag_.clear(std::memory_order_release);
    }
private:
    std::atomic_flag flag_ = ATOMIC_FLAG_INIT;
};

void demo_spinlock_fixes_race() {
    std::cout << "\nDemo 4: same counter guarded by a hand-built spinlock (the fix)\n";
    constexpr int kThreads = 8, kIters = 50000;
    const long expected = static_cast<long>(kThreads) * kIters;

    Spinlock sl;
    long counter = 0;                  // still a plain long, but now protected
    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t)
        ts.emplace_back([&] {
            for (int i = 0; i < kIters; ++i) {
                sl.lock();
                ++counter;             // critical section: exactly one thread here
                sl.unlock();
            }
        });
    for (auto& th : ts) th.join();
    std::cout << "  expected=" << expected << " actual=" << counter
              << (counter == expected ? "  OK -- mutual exclusion holds\n"
                                      : "  MISMATCH\n");
    std::cout << "  Note: a spinlock is a LOCK -- it is blocking, not lock-free.\n"
                 "  Its VALUE here is showing acquire/release build a barrier; use\n"
                 "  it only for very short critical sections (spinning burns CPU).\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 26: Lock-Free Concepts -- Atomics, CAS, Progress Guarantees\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_cas_semantics();
    curriculum::demo_counter_two_ways();
    curriculum::demo_nonatomic_rmw_loses_updates();
    curriculum::demo_spinlock_fixes_race();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. CAS = 'if the value is still X, set it to Y and say so; else write\n"
        "     the current value back into my expected variable and say it failed.'\n"
        "  2. The CAS retry loop (read, compute, CAS, loop-on-failure) is the core\n"
        "     shape of lock-free code; failure means SOMEONE ELSE progressed.\n"
        "  3. Progress: blocking < obstruction-free < lock-free < wait-free.\n"
        "     Lock-free = system always advances; wait-free = every thread does.\n"
        "  4. fetch_add is wait-free (one instruction, no starvation). A CAS loop\n"
        "     is lock-free but NOT wait-free -- a thread can lose the race forever.\n"
        "  5. compare_exchange_weak can fail spuriously but is cheaper on LL/SC;\n"
        "     use weak inside a loop, strong for a one-shot check.\n"
        "  6. Spinlock: acquire on lock(), release on unlock() -> a happens-before\n"
        "     barrier that gives mutual exclusion. It is a LOCK (blocking), best\n"
        "     for tiny critical sections. Next stop: hazard pointers in week 6.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - Preshing on Programming, "An Introduction to Lock-Free Programming" -- the
//   map of the territory: what "lock-free" really means and the ABA/CAS traps
//   https://preshing.com/20120612/an-introduction-to-lock-free-programming/
// - cppreference: std::atomic::compare_exchange_weak/strong -- the CAS on which
//   every lock-free algorithm is built, and weak-vs-strong / spurious failure
//   https://en.cppreference.com/w/cpp/atomic/atomic/compare_exchange
// - C++ Core Guidelines, CP.100-CP.201 -- "Don't use lock-free programming
//   unless you absolutely have to" and the rules for when you must
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp100-dont-use-lock-free-programming-unless-you-absolutely-have-to
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.7 -- writing
//   lock-free data structures and reasoning about progress guarantees.
// =============================================================================
