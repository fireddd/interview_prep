#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <queue>
#include <string>
#include <thread>
#include <vector>

/*
Day 38: Thread Pools and Work Distribution
==========================================

Spawning a fresh std::thread for every small task is wasteful: thread creation
costs microseconds and the OS caps how many you can have. The standard fix is a
*thread pool* -- a fixed set of worker threads that stay alive and pull tasks
from a shared work queue. You submit work; a free worker picks it up. Pool size
is usually std::thread::hardware_concurrency() (the number of hardware threads),
because for CPU-bound work more threads than cores just causes *oversubscription*
(threads fighting over cores, adding context-switch overhead with no speedup).

Once you have a pool, the real question is *how you split the work*. Two schemes:

  - Static partitioning: divide the input into N equal ranges up front, one per
    worker. Zero coordination once launched -- but if some ranges are heavier
    than others, the fast workers finish and sit idle while one straggler runs.
    That is *load imbalance*, and it caps your speedup.
  - Dynamic partitioning: chop the input into many small chunks and let workers
    grab the next chunk whenever they finish one (here, via a single shared
    std::atomic<size_t> "next chunk" cursor). Slightly more coordination, but the
    load self-balances -- a worker that draws easy chunks simply comes back for
    more. *Work stealing* is the same idea taken further: each worker has its own
    deque and idle workers steal from busy ones' tails.

We make the imbalance real with prime counting. Testing whether k is prime by
trial division costs about sqrt(k) work, so LARGER numbers are more expensive.
Split [2, N) into equal ranges and the worker holding the top range does the
most work -- a built-in straggler. Dynamic chunks erase that gap. We time all
three (single-threaded baseline, static, dynamic) and print the speedup =
baseline_time / parallel_time. The prime COUNT is identical across all three
(that is asserted); only the time differs.

What you will be able to do after this lesson:
    - Implement a thread pool with a work queue and futures, and shut it down
      cleanly without dropping queued tasks.
    - Explain oversubscription and why pool size tracks hardware_concurrency.
    - Show measured speedup and explain when static partitioning underperforms.
    - Contrast static, dynamic, and work-stealing load balancing.

Interview checkpoints:
    - "Implement a thread pool with a work queue. How do you size it and shut it
      down cleanly without losing queued tasks?"
    - "You partition 10k instruments across N workers but throughput plateaus at
      4 threads on a 16-core box. Likely bottlenecks and how to diagnose?"
    - "Why does per-worker local accumulation beat a shared atomic accumulator?"
*/

namespace curriculum {

using Clock = std::chrono::steady_clock;
static double ms_since(Clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

// --- A real thread pool -------------------------------------------------------
// Workers block on a condition variable until a task arrives or the pool stops.
// Invariant: tasks_ holds pending work; stop_ flips true exactly once, in the
// destructor, AFTER which no task is added. mu_ protects both. Clean shutdown:
// the destructor lets every already-queued task run, then joins the workers.
class ThreadPool {
public:
    explicit ThreadPool(unsigned n) {
        for (unsigned i = 0; i < n; ++i)
            workers_.emplace_back([this] { worker_loop(); });
    }
    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    // Submit a callable; get a future for its result.
    template <class F>
    auto submit(F f) -> std::future<decltype(f())> {
        using R = decltype(f());
        auto task = std::make_shared<std::packaged_task<R()>>(std::move(f));
        std::future<R> fut = task->get_future();
        {
            std::lock_guard<std::mutex> lk(mu_);
            tasks_.emplace([task] { (*task)(); });
        }
        cv_.notify_one();
        return fut;
    }

    ~ThreadPool() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            stop_ = true;                 // no more tasks after this point
        }
        cv_.notify_all();
        for (auto& w : workers_) w.join();   // drains remaining queued tasks
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> task;
            {
                std::unique_lock<std::mutex> lk(mu_);
                cv_.wait(lk, [this] { return stop_ || !tasks_.empty(); });
                // Run all queued tasks even after stop_ is set, THEN exit.
                if (stop_ && tasks_.empty()) return;
                task = std::move(tasks_.front());
                tasks_.pop();
            }
            task();
        }
    }

    std::vector<std::thread> workers_;
    std::queue<std::function<void()>> tasks_;
    std::mutex mu_;
    std::condition_variable cv_;
    bool stop_ = false;
};

// Trial division: cost grows ~sqrt(k), so bigger k is more expensive to test.
static bool is_prime(std::uint64_t k) {
    if (k < 2) return false;
    if (k % 2 == 0) return k == 2;
    for (std::uint64_t d = 3; d * d <= k; d += 2)
        if (k % d == 0) return false;
    return true;
}

static long count_primes_in(std::uint64_t lo, std::uint64_t hi) {
    long c = 0;
    for (std::uint64_t k = lo; k < hi; ++k) c += is_prime(k);
    return c;
}

constexpr std::uint64_t kN = 600000;   // count primes in [2, kN)

// Baseline: one thread.
long baseline_count(double& time_ms) {
    auto t0 = Clock::now();
    long c = count_primes_in(2, kN);
    time_ms = ms_since(t0);
    return c;
}

// Static: N equal ranges, one task each. The top range is the straggler.
long static_count(ThreadPool& pool, unsigned n, double& time_ms) {
    auto t0 = Clock::now();
    std::vector<std::future<long>> parts;
    const std::uint64_t span = (kN - 2 + n - 1) / n;   // ceil division
    for (unsigned i = 0; i < n; ++i) {
        std::uint64_t lo = 2 + i * span;
        std::uint64_t hi = std::min<std::uint64_t>(lo + span, kN);
        if (lo >= hi) break;
        parts.push_back(pool.submit([lo, hi] { return count_primes_in(lo, hi); }));
    }
    long total = 0;
    for (auto& f : parts) total += f.get();
    time_ms = ms_since(t0);
    return total;
}

// Dynamic: many small chunks pulled via a shared atomic cursor -> self-balancing.
long dynamic_count(ThreadPool& pool, unsigned n, double& time_ms) {
    auto t0 = Clock::now();
    constexpr std::uint64_t kChunk = 2000;
    std::atomic<std::uint64_t> cursor{2};     // next unclaimed number
    std::vector<std::future<long>> parts;
    for (unsigned i = 0; i < n; ++i) {
        parts.push_back(pool.submit([&cursor] {
            long local = 0;                   // per-worker partial (no sharing)
            for (;;) {
                std::uint64_t lo = cursor.fetch_add(kChunk, std::memory_order_relaxed);
                if (lo >= kN) break;
                std::uint64_t hi = std::min<std::uint64_t>(lo + kChunk, kN);
                local += count_primes_in(lo, hi);
            }
            return local;
        }));
    }
    long total = 0;
    for (auto& f : parts) total += f.get();
    time_ms = ms_since(t0);
    return total;
}

void demo_pool_speedup() {
    const unsigned hw = std::max(2u, std::thread::hardware_concurrency());
    std::cout << "Demo: count primes in [2, " << kN << ") on " << hw
              << " hardware threads\n";

    double t_base = 0, t_static = 0, t_dyn = 0;
    long c_base = baseline_count(t_base);

    // One pool reused for both parallel schemes (workers stay alive).
    ThreadPool pool(hw);
    long c_static = static_count(pool, hw, t_static);
    long c_dyn = dynamic_count(pool, hw, t_dyn);

    std::cout << "  prime count: baseline=" << c_base
              << " static=" << c_static << " dynamic=" << c_dyn
              << (c_base == c_static && c_static == c_dyn ? "  (all agree)\n"
                                                          : "  MISMATCH\n");
    std::printf("  baseline : %8.1f ms  (1 thread)\n", t_base);
    std::printf("  static   : %8.1f ms  speedup %.2fx  (equal ranges; top range straggles)\n",
                t_static, t_base / t_static);
    std::printf("  dynamic  : %8.1f ms  speedup %.2fx  (small chunks self-balance)\n",
                t_dyn, t_base / t_dyn);
    std::cout << "  Dynamic usually edges out static here because equal ranges\n"
              << "  give the top range ~sqrt(N)-costlier numbers -- a straggler.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 38: Thread Pools and Work Distribution\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_pool_speedup();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A thread pool keeps N workers alive pulling tasks from a queue --\n"
        "     avoids per-task thread creation. Size ~ hardware_concurrency for\n"
        "     CPU-bound work; more threads than cores = oversubscription.\n"
        "  2. Clean shutdown: set stop_, notify all, join; let queued tasks run\n"
        "     first so none are dropped. submit() returns a future for results.\n"
        "  3. Static partitioning (equal ranges) has zero coordination but stalls\n"
        "     on load imbalance -- one heavy range caps the speedup.\n"
        "  4. Dynamic partitioning (small chunks via an atomic cursor) self-\n"
        "     balances; work stealing generalizes it with per-worker deques.\n"
        "  5. Each worker accumulates a LOCAL partial and merges once at the end,\n"
        "     avoiding a contended shared atomic on the hot path.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference std::async — launching a task backed by a future; the std
//   primitive a hand-rolled thread pool generalizes —
//   https://en.cppreference.com/w/cpp/thread/async
// - cppreference std::future — retrieving an off-thread result and
//   propagating exceptions across the boundary —
//   https://en.cppreference.com/w/cpp/thread/future
// - Wikipedia: Thread pool — pool sizing, the shared work queue, and why
//   oversubscription hurts CPU-bound work —
//   https://en.wikipedia.org/wiki/Thread_pool
// =============================================================================
