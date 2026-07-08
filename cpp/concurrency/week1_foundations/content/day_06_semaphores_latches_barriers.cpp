#include <atomic>
#include <barrier>
#include <chrono>
#include <iostream>
#include <latch>
#include <semaphore>
#include <string>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Day 6: Semaphores, Latches, and Barriers
========================================

A mutex is one specific tool: mutual exclusion, one holder, released by the same
thread that took it. C++20 adds three more coordination primitives that solve
different problems. Knowing WHICH to reach for is the interview.

1) std::counting_semaphore<Max> -- a permit counter.
   Construct it with N permits. acquire() takes a permit (blocking if none are
   left); release() returns one. It bounds how many threads may be in a region
   at once -- e.g. "at most 8 concurrent downloads" or a connection pool of size
   N. Two ways it differs from a mutex, both interview favorites:
     - COUNT: a mutex allows exactly one holder; a semaphore allows up to N.
     - OWNERSHIP: a mutex must be released by the thread that locked it; a
       semaphore permit can be released by a DIFFERENT thread than acquired it.
       That's what makes it a signaling tool, not just a lock. A
       std::binary_semaphore is just counting_semaphore<1>; unlike a mutex it can
       be posted by another thread (handy for "thread A signals thread B").

2) std::latch -- a one-shot countdown gate.
   Initialize with a count. Threads call count_down(); anyone can wait() until it
   reaches zero. Once it hits zero it stays open forever -- SINGLE USE. Perfect
   for "wait until all N workers have finished startup" or "the main thread
   blocks until all results are in".

3) std::barrier -- a REUSABLE phase synchronizer.
   Initialize with a participant count N (and optionally a completion function).
   Each participant calls arrive_and_wait(); all block until the N-th arrives,
   then they're all released together AND the barrier RESETS for the next phase.
   Use it for iterative/phased algorithms where every thread must finish phase k
   before any starts phase k+1 (simulation steps, map then reduce, etc.). The
   optional completion function runs once, on one thread, at each phase boundary
   -- a natural place to do the "between phases" bookkeeping.

Latch vs barrier is THE question: latch = one-shot, "all reach here once, then
done"; barrier = reusable, "all reach here every phase". If you need 200 workers
to rendezvous once, use a latch; if they rendezvous at the end of every round,
use a barrier.

What you will be able to do after this lesson:
    - Bound concurrency with a counting_semaphore and verify the cap holds.
    - Use a binary_semaphore to signal one thread from another.
    - Gate a coordinator on N workers with a latch.
    - Drive a multi-phase computation with a reusable barrier.

Interview checkpoints:
    - "Implement a connection pool with std::counting_semaphore."
    - "Mutex vs counting_semaphore -- when each? Why can a semaphore be released
       by a different thread than acquired it?"
    - "std::latch vs std::barrier -- 200 workers must reach a checkpoint; which?"
*/


namespace curriculum {

// --- Demo 1: counting_semaphore bounds concurrency ---------------------------
// A connection pool of size kPermits: at most kPermits threads may be "inside"
// at once. We track the live count and assert it never exceeds the cap.
void demo_counting_semaphore() {
    std::cout << "Demo 1: counting_semaphore as a bounded connection pool\n";
    constexpr int kPermits = 3;
    constexpr int kWorkers = 12;
    std::counting_semaphore<kPermits> pool(kPermits);

    std::atomic<int> inside{0};
    std::atomic<int> max_inside{0};

    std::vector<std::thread> ts;
    for (int i = 0; i < kWorkers; ++i) {
        ts.emplace_back([&] {
            pool.acquire();                 // take a permit (block if none free)
            int now = inside.fetch_add(1, std::memory_order_relaxed) + 1;
            // record the high-water mark of concurrent holders
            int prev = max_inside.load(std::memory_order_relaxed);
            while (now > prev &&
                   !max_inside.compare_exchange_weak(prev, now,
                                                     std::memory_order_relaxed)) {}
            std::this_thread::sleep_for(5ms);   // "use the connection"
            inside.fetch_sub(1, std::memory_order_relaxed);
            pool.release();                 // return the permit
        });
    }
    for (auto& t : ts) t.join();
    std::cout << "  " << kWorkers << " workers, pool size " << kPermits
              << " -> max concurrent holders = " << max_inside.load()
              << (max_inside.load() <= kPermits ? "  (cap respected)\n"
                                                : "  BUG: cap exceeded\n");
}

// --- Demo 2: binary_semaphore signals across threads -------------------------
// Unlike a mutex, a binary_semaphore can be released by a thread that never
// acquired it -- so it's a clean one-shot "go!" signal from A to B.
void demo_binary_semaphore() {
    std::cout << "Demo 2: binary_semaphore as a cross-thread signal\n";
    std::binary_semaphore go{0};   // start empty: B will block until A posts
    int handoff = 0;

    std::thread worker([&] {
        go.acquire();              // wait for the signal from main
        // Safe to read handoff: acquire synchronizes-with the releaser's post.
        std::cout << "  worker woke on signal, received handoff=" << handoff << "\n";
    });

    std::this_thread::sleep_for(5ms);
    handoff = 42;
    std::cout << "  main posts the signal\n";
    go.release();                  // released by a DIFFERENT thread than acquires
    worker.join();
}

// --- Demo 3: latch gates a coordinator on N workers (one-shot) ---------------
// The coordinator must not read results until all workers have produced them.
// Each worker writes its own slot (disjoint -> no race) then count_down(); the
// coordinator wait()s for zero, then reads. The latch is used exactly once.
void demo_latch() {
    std::cout << "Demo 3: latch -- coordinator waits for all workers (one-shot)\n";
    constexpr int kWorkers = 6;
    std::latch done(kWorkers);
    std::vector<int> results(kWorkers, 0);

    std::vector<std::thread> ts;
    for (int i = 0; i < kWorkers; ++i) {
        ts.emplace_back([&, i] {
            results[i] = (i + 1) * (i + 1);   // each worker owns slot i
            done.count_down();                // "I'm finished"
        });
    }
    done.wait();   // blocks until all kWorkers have counted down (then stays open)

    int sum = 0;
    for (int r : results) sum += r;
    std::cout << "  all " << kWorkers << " workers done; sum of squares = " << sum
              << " (read only after latch reached 0)\n";
    for (auto& t : ts) t.join();
}

// --- Demo 4: barrier drives a multi-phase computation (reusable) -------------
// kWorkers threads run kPhases rounds. In each round every worker adds to its
// slot, then arrive_and_wait() -- no worker starts round k+1 until all finished
// round k. The completion function runs once per phase, on one thread, at the
// boundary: we use it to snapshot the running total for that phase.
void demo_barrier() {
    std::cout << "Demo 4: barrier -- reusable phase sync across rounds\n";
    constexpr int kWorkers = 4;
    constexpr int kPhases = 3;
    // slots are atomic so the completion function may read them concurrently
    // with the (already-arrived) writers with defined semantics -- no data race.
    std::vector<std::atomic<long long>> slots(kWorkers);
    for (auto& s : slots) s.store(0, std::memory_order_relaxed);
    std::atomic<int> phase{0};
    std::vector<long long> phase_totals(kPhases, 0);

    // Completion function: invoked by the runtime once, when the last worker of
    // a phase arrives, BEFORE any worker is released into the next phase. It runs
    // in isolation from the workers, so phase_totals needs no extra lock.
    auto on_phase_end = [&]() noexcept {
        int p = phase.load(std::memory_order_relaxed);
        long long t = 0;
        for (auto& s : slots) t += s.load(std::memory_order_relaxed);
        if (p < kPhases) phase_totals[p] = t;
        phase.fetch_add(1, std::memory_order_relaxed);
    };

    std::barrier sync(kWorkers, on_phase_end);

    std::vector<std::thread> ts;
    for (int w = 0; w < kWorkers; ++w) {
        ts.emplace_back([&, w] {
            for (int p = 0; p < kPhases; ++p) {
                slots[w].fetch_add(w + 1, std::memory_order_relaxed);  // this phase
                sync.arrive_and_wait();     // rendezvous; barrier resets after
            }
        });
    }
    for (auto& t : ts) t.join();

    std::cout << "  per-phase running totals: ";
    for (int p = 0; p < kPhases; ++p) std::cout << phase_totals[p] << (p + 1 < kPhases ? ", " : "\n");
    std::cout << "  (each phase adds 1+2+3+4=10, so totals grow 10, 20, 30)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 6: Semaphores, Latches, and Barriers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_counting_semaphore();
    std::cout << '\n';
    curriculum::demo_binary_semaphore();
    std::cout << '\n';
    curriculum::demo_latch();
    std::cout << '\n';
    curriculum::demo_barrier();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. counting_semaphore<Max> is a permit counter: acquire/release bound\n"
        "     how many threads are in a region (pools, concurrency caps).\n"
        "  2. Unlike a mutex, a semaphore permit can be released by a different\n"
        "     thread than acquired it -- so it also works as a signal.\n"
        "  3. std::latch is a ONE-SHOT countdown gate: wait until N count_downs,\n"
        "     then it stays open. Great for 'wait for all workers to finish'.\n"
        "  4. std::barrier is REUSABLE: all N arrive_and_wait each phase, then it\n"
        "     resets. Its completion function runs once per phase boundary.\n"
        "  5. Rendezvous once -> latch; rendezvous every round -> barrier.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::counting_semaphore — an acquire/release counter
//   for bounding concurrent access to N resources (C++20)
//   https://en.cppreference.com/w/cpp/thread/counting_semaphore
// - cppreference: std::latch — a single-use downward counter that
//   threads wait on until it reaches zero
//   https://en.cppreference.com/w/cpp/thread/latch
// - cppreference: std::barrier — a reusable rendezvous with an optional
//   completion function run at the end of each phase
//   https://en.cppreference.com/w/cpp/thread/barrier
// - Rainer Grimm (Modernes C++): "Semaphores in C++20" — counting vs
//   binary semaphores and using them as lightweight signals
//   https://www.modernescpp.com/index.php/semaphores-in-c-20/
// =============================================================================
