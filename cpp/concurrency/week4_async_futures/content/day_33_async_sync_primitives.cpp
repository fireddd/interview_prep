#include <atomic>
#include <barrier>
#include <chrono>
#include <future>
#include <iostream>
#include <latch>
#include <mutex>
#include <semaphore>
#include <string>
#include <thread>
#include <vector>

/*
Day 33: Coordination Primitives -- latch, barrier, counting_semaphore
=====================================================================

Yesterday you waited for N tasks by collecting their futures. That gives you
results and exceptions, but it is heavier than you need when you only want to
coordinate WHEN threads run relative to each other. C++20 adds three small,
purpose-built coordination primitives. Each answers a different "when" question.

std::latch is a single-use down-counter. You construct it with a count N. Any
thread can call count_down() to decrement it (usually a worker announcing "I
finished"), and any thread can call wait() to block until the counter reaches
zero. Once it hits zero it stays there forever -- a latch cannot be reset or
reused. That is the whole point: it models a one-time "gate" that opens when N
things have happened. The canonical use is "wait for N worker tasks to all
finish before the main thread proceeds": each worker calls count_down() as it
ends, the main thread calls wait(). There is also arrive_and_wait(), which
count_downs and then waits in one call -- handy for a "start together" gun where
K threads each arrive and none proceeds until all K have.

std::barrier is the REUSABLE cousin of a latch, built for phased computation. A
group of threads repeatedly does round-based work: everyone computes phase 1,
then all must rendezvous before anyone starts phase 2, and so on. You build the
barrier with the number of participating threads. Each thread calls
arrive_and_wait() at the end of a round; the barrier blocks all of them until
the last one arrives, then releases everyone together and AUTOMATICALLY RESETS
for the next round. You may supply a "completion function" that runs exactly
once, on one thread, at the instant the phase completes and before anyone is
released -- the perfect place to publish the round's aggregated result or print
"round done." (A subtle rule: that completion function must not throw and should
be cheap, because everyone is blocked waiting on it.)

std::counting_semaphore<Max> is a permit counter. You initialize it with some
number of permits P. acquire() takes one permit, blocking if none are available;
release() gives one back, potentially unblocking a waiter. Unlike a mutex, a
semaphore has no notion of an "owner" -- any thread may release, and the count
can exceed one -- so it models "at most P threads may be inside this region at
once" (bounding concurrency, e.g. limiting how many threads hit a database pool)
or "signal that something is available" (a producer release()s, a consumer
acquire()s). The template parameter Max is the largest value the count may reach
(use std::counting_semaphore<> for the default max, or binary_semaphore for a
0/1 permit). RAII helps here too: acquire in a scope guard, release on exit.

The recurring interview question is "how do I wait for N tasks?" You now have
three answers with a clear ranking. Futures (Day 32): use when you need each
task's RESULT and want exceptions propagated. A latch: use when you only need
"all N are done," no results, no exceptions -- it is a single atomic counter, far
cheaper than N shared-state futures. A barrier: use when the SAME group syncs
repeatedly across rounds. Picking the lightest primitive that expresses your
actual requirement is exactly what senior reviewers look for.

What you will be able to do after this lesson:
    - Use std::latch to block until N workers have all finished.
    - Use std::barrier with a completion function for round-based work.
    - Use std::counting_semaphore to bound concurrent access to P holders.
    - Explain futures vs latch vs barrier for "wait for N tasks."

Interview checkpoints:
    - "Latch vs barrier -- which is reusable, and what resets a barrier?"
    - "How does a semaphore differ from a mutex (ownership, count)?"
    - "You need max 3 threads in a section at once. Which primitive, and how?"
    - "When is a latch the right tool over collecting N futures?"
*/

namespace curriculum {

// Mutex-guarded line printer (std::syncstream may be unavailable on libc++).
// The mutex protects std::cout; invariant: one full line is emitted atomically.
std::mutex g_cout_mtx;
template <class... Args>
void say(Args&&... args) {
    std::scoped_lock lock(g_cout_mtx);
    (std::cout << ... << args) << '\n';
}

// --- Demo 1: std::latch -- wait for N workers to all finish ------------------
// The main thread must not proceed until all N workers have done their work.
// Each worker count_down()s as it finishes; main wait()s for zero. The latch is
// single-use: after it opens it is done, exactly matching "all tasks complete."
void demo_latch_wait_for_all() {
    say("Demo 1: latch -- block until N worker tasks finish");

    constexpr int kWorkers = 4;
    std::latch done(kWorkers);                 // counter starts at 4
    std::atomic<int> completed{0};             // just for a visible tally

    std::vector<std::thread> workers;
    for (int i = 0; i < kWorkers; ++i) {
        workers.emplace_back([i, &done, &completed] {
            std::this_thread::sleep_for(std::chrono::milliseconds(5 * (i + 1)));
            completed.fetch_add(1, std::memory_order_relaxed);  // relaxed: the
            // latch below provides the happens-before; this is a mere counter.
            done.count_down();                 // "I finished" -> decrement
        });
    }

    done.wait();  // blocks until all 4 count_down()s have happened
    say("  latch opened: all ", completed.load(), " workers finished before we ",
        "continued");

    for (auto& w : workers) w.join();
}

// --- Demo 2: std::barrier -- round-based rendezvous with completion fn --------
// 3 workers do 3 rounds. In each round every worker adds to a shared per-round
// accumulator, then arrive_and_wait()s. The completion function runs ONCE per
// round (on whichever thread arrives last), prints the round total, and resets
// the accumulator for the next round -- all while every worker is safely
// blocked, so no lock is needed inside it. The barrier auto-resets each round.
void demo_barrier_phased_rounds() {
    say("Demo 2: barrier -- 3 workers, 3 rounds, completion fn per round");

    constexpr int kWorkers = 3;
    constexpr int kRounds = 3;
    std::atomic<int> round_sum{0};   // this round's accumulator (workers add)
    std::atomic<int> round_no{0};    // which round just completed

    // Completion function: runs once per phase, single-threaded, with all
    // workers blocked. Safe to read/print/reset shared state here without locks.
    auto on_round_complete = [&round_sum, &round_no]() noexcept {
        int r = round_no.fetch_add(1, std::memory_order_relaxed) + 1;
        say("  round ", r, " done: sum of contributions = ",
            round_sum.load(std::memory_order_relaxed));
        round_sum.store(0, std::memory_order_relaxed);  // reset for next round
    };

    std::barrier sync_point(kWorkers, on_round_complete);

    std::vector<std::thread> workers;
    for (int w = 0; w < kWorkers; ++w) {
        workers.emplace_back([w, &round_sum, &sync_point] {
            for (int r = 0; r < kRounds; ++r) {
                // Each worker contributes (worker_id + 1) this round.
                round_sum.fetch_add(w + 1, std::memory_order_relaxed);
                // Rendezvous: block until all 3 arrive; last arrival triggers
                // the completion fn, then all are released together.
                sync_point.arrive_and_wait();
            }
        });
    }
    for (auto& w : workers) w.join();
    say("  (each round total is 1+2+3 = 6; the barrier reset between rounds)");
}

// --- Demo 3: std::counting_semaphore -- bound concurrency to P holders -------
// 8 threads contend for a section, but the semaphore has only 3 permits, so at
// most 3 may be "inside" at once. We track the live count with an atomic and
// record its peak; the assertion-style check is that the peak never exceeds the
// permit count. acquire() blocks when permits are exhausted; release() frees one.
void demo_semaphore_bounds_concurrency() {
    say("Demo 3: counting_semaphore -- at most P concurrent holders");

    constexpr int kThreads = 8;
    constexpr int kPermits = 3;
    std::counting_semaphore<kPermits> slots(kPermits);  // 3 permits available

    std::atomic<int> inside{0};     // how many threads are currently inside
    std::atomic<int> peak{0};       // high-water mark of `inside`

    std::vector<std::thread> threads;
    for (int i = 0; i < kThreads; ++i) {
        threads.emplace_back([&slots, &inside, &peak] {
            slots.acquire();        // take a permit (blocks if all 3 are taken)
            {
                int now = inside.fetch_add(1, std::memory_order_relaxed) + 1;
                // Publish a new peak if we set a record. Simple CAS-free update:
                // relaxed loads/stores are fine for a diagnostic max here.
                int seen = peak.load(std::memory_order_relaxed);
                while (now > seen &&
                       !peak.compare_exchange_weak(seen, now,
                                                   std::memory_order_relaxed)) {
                    // seen was refreshed to the current peak; retry if we still
                    // beat it, otherwise the loop condition (now > seen) exits.
                }
                std::this_thread::sleep_for(std::chrono::milliseconds(5));
                inside.fetch_sub(1, std::memory_order_relaxed);
            }
            slots.release();        // return the permit; may wake a waiter
        });
    }
    for (auto& t : threads) t.join();

    int observed_peak = peak.load();
    say("  ", kThreads, " threads, ", kPermits, " permits -> peak concurrency ",
        "observed = ", observed_peak, " (must be <= ", kPermits, ") -> ",
        (observed_peak <= kPermits ? "bounded correctly" : "VIOLATION"));
}

// --- Demo 4: the futures-vs-latch decision, made concrete --------------------
// The same job ("run N tasks, wait for all") done two ways so the trade-off is
// visible. With a latch we learn only that all finished. With futures we also
// recover each task's result. Same synchronization outcome, different payload.
void demo_futures_vs_latch() {
    say("Demo 4: 'wait for N tasks' -- latch (no results) vs futures (results)");

    constexpr int kN = 4;

    // (a) Latch version: coordination only.
    {
        std::latch done(kN);
        std::vector<std::thread> workers;
        for (int i = 0; i < kN; ++i) {
            workers.emplace_back([&done] {
                std::this_thread::sleep_for(std::chrono::milliseconds(3));
                done.count_down();
            });
        }
        done.wait();
        for (auto& w : workers) w.join();
        say("  latch  : all ", kN, " tasks done (no results carried back)");
    }

    // (b) Futures version: coordination PLUS results.
    {
        std::vector<std::future<int>> futures;
        for (int i = 0; i < kN; ++i) {
            futures.push_back(std::async(std::launch::async, [i] {
                std::this_thread::sleep_for(std::chrono::milliseconds(3));
                return i * i;
            }));
        }
        int total = 0;
        for (auto& f : futures) total += f.get();  // waits AND collects results
        say("  futures: all ", kN, " tasks done; sum of squares = ", total,
            " (results recovered)");
    }

    say("  -> identical 'all done' guarantee; futures additionally carry data",
        " and exceptions, at the cost of N shared states.");
}

}  // namespace curriculum

int main() {
    std::cout << "Day 33: Coordination Primitives -- latch, barrier, semaphore\n";
    std::cout << std::string(72, '=') << "\n";

    curriculum::demo_latch_wait_for_all();
    std::cout << '\n';
    curriculum::demo_barrier_phased_rounds();
    std::cout << '\n';
    curriculum::demo_semaphore_bounds_concurrency();
    std::cout << '\n';
    curriculum::demo_futures_vs_latch();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. std::latch: single-use down-counter. Workers count_down(), waiters\n"
        "     wait() until zero. Cannot be reset -- models a one-time gate.\n"
        "  2. std::barrier: REUSABLE rendezvous for phased work. arrive_and_wait()\n"
        "     each round; the optional completion fn runs once per phase, on one\n"
        "     thread, with all others blocked -- then the barrier auto-resets.\n"
        "  3. std::counting_semaphore<Max>: a permit counter. acquire()/release()\n"
        "     bound concurrency to P holders or signal availability. No owner,\n"
        "     unlike a mutex, and the count may exceed one.\n"
        "  4. 'Wait for N tasks': futures give results + exceptions; a latch is a\n"
        "     lighter counter when you only need 'all done'; a barrier fits when\n"
        "     the same group syncs repeatedly. Pick the lightest that fits.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::latch -- the single-use countdown gate: N threads
//   arrive, everyone waiting is released once the count hits zero
//   https://en.cppreference.com/w/cpp/thread/latch
// - cppreference: std::barrier -- the REUSABLE rendezvous for a fixed group of
//   threads that must sync at the end of each phase, with a completion function
//   https://en.cppreference.com/w/cpp/thread/barrier
// - cppreference: std::counting_semaphore -- a permit counter for bounding how
//   many threads enter a resource; acquire() blocks, release() returns a permit
//   https://en.cppreference.com/w/cpp/thread/counting_semaphore
// =============================================================================
