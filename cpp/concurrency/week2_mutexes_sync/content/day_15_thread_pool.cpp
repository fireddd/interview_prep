#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <functional>
#include <future>
#include <iostream>
#include <memory>
#include <mutex>
#include <queue>
#include <stdexcept>
#include <string>
#include <thread>
#include <type_traits>
#include <vector>

/*
Day 15: A Fixed-Size Thread Pool
================================

Spawning one `std::thread` per task is wasteful: thread creation costs
microseconds and thousands of kernel threads thrash the scheduler. A *thread
pool* fixes this. You create N long-lived worker threads once, then feed them
short *tasks* through a shared queue. Workers sit blocked on a condition
variable until a task arrives, run it, and loop back for the next one. The pool
decouples "how much work exists" from "how many threads run it" -- the classic
producer/consumer pattern, where the producers are callers of `submit()` and the
consumers are the workers.

The subtle part is getting a *result* back. A worker runs your task on some
other thread; how does the value (or the exception it threw) reach the caller?
The answer is `std::packaged_task<R()>` -- a callable that, when invoked, stores
whatever its wrapped function returns (or throws) into an associated
`std::future<R>`. The caller holds the future and calls `.get()`, which blocks
until the worker runs the task and then hands back the value -- or re-throws the
exception across the thread boundary. That single mechanism gives us both
value-return and exception-propagation for free.

Two design questions every interviewer drills into:

  1. Shutdown. When the pool dies, workers must stop cleanly. We set a `stopping_`
     flag under the mutex, `notify_all()` so every parked worker re-checks its
     predicate, and `join()` all workers. There are two flavors: *drain* (finish
     every queued task first) and *cancel* (drop the pending queue, keep only
     what is already running). Both must join every worker -- never detach, or
     you leak threads and risk touching freed pool state after `main` returns.

  2. Backpressure. An unbounded queue is a memory leak waiting to happen: if
     producers submit faster than workers drain, the queue grows without bound.
     A *bounded* queue applies backpressure -- `submit()` blocks on a not-full
     condition variable until a slot frees, so a fast producer is throttled to
     the pool's real throughput instead of exhausting RAM.

Every shared datum here lives under one mutex `mu_`: the task queue, the
`stopping_` flag, and the depth counter. Invariant: no worker or submitter ever
touches the queue without holding `mu_`. The futures carry their own internal
synchronization, so a `.get()` on the calling thread happens-after the worker's
write of the result.

What you will be able to do after this lesson:
    - Build a thread pool whose submit() returns std::future<T> via packaged_task.
    - Surface both return values AND exceptions from a task to its caller.
    - Implement drain-vs-cancel shutdown that joins every worker with no leak.
    - Add backpressure to a queue so a fast producer blocks instead of OOMing.

Interview checkpoints:
    - "Design a fixed-size thread pool: work queue, worker lifecycle, shutdown."
    - "How do results and exceptions get back from a task? Show packaged_task."
    - "Your submit queue is unbounded and memory climbs -- add backpressure."
    - "Shut down without losing tasks or leaking threads: stop flag, notify_all, join."
*/


namespace curriculum {

// A fixed-size thread pool. `capacity == 0` means an unbounded queue; any
// positive capacity bounds the queue and makes submit() block when full.
class ThreadPool {
public:
    explicit ThreadPool(std::size_t num_threads, std::size_t capacity = 0)
        : capacity_(capacity) {
        if (num_threads == 0) num_threads = 1;
        workers_.reserve(num_threads);
        for (std::size_t i = 0; i < num_threads; ++i) {
            workers_.emplace_back([this] { worker_loop(); });
        }
    }

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    // The destructor always drains and joins -- no detached, leaked threads.
    ~ThreadPool() {
        close(/*drain=*/true);
        join();
    }

    // Enqueue a nullary callable. Returns a future for its result. If the queue
    // is bounded and full, this blocks (backpressure) until a slot frees.
    // Throws if the pool is already stopping.
    template <class F>
    auto submit(F&& f) -> std::future<std::invoke_result_t<F>> {
        using R = std::invoke_result_t<F>;
        // packaged_task is move-only; wrap in shared_ptr so the type-erased job
        // (std::function, which requires copyability) can hold it.
        auto task = std::make_shared<std::packaged_task<R()>>(std::forward<F>(f));
        std::future<R> fut = task->get_future();
        {
            std::unique_lock<std::mutex> lk(mu_);
            not_full_.wait(lk, [this] {
                return stopping_ || capacity_ == 0 || queue_.size() < capacity_;
            });
            if (stopping_) {
                throw std::runtime_error("submit() on a stopped ThreadPool");
            }
            queue_.emplace([task] { (*task)(); });
            max_depth_ = std::max(max_depth_, queue_.size());
        }
        not_empty_.notify_one();
        return fut;
    }

    // Stop accepting work. drain=true keeps the queue so workers finish it;
    // drain=false clears the pending queue (cancel), keeping only running tasks.
    // Idempotent, and never joins (so it cannot deadlock a still-running task).
    void close(bool drain) {
        {
            std::unique_lock<std::mutex> lk(mu_);
            if (stopping_) return;
            stopping_ = true;
            if (!drain) {
                std::queue<std::function<void()>> empty;
                std::swap(queue_, empty);  // cancel: drop pending tasks
            }
        }
        not_empty_.notify_all();  // wake every parked worker to re-check
        not_full_.notify_all();   // wake any submitter blocked on backpressure
    }

    // Join all workers. Idempotent (joinable() guards a second call).
    void join() {
        for (auto& w : workers_) {
            if (w.joinable()) w.join();
        }
    }

    // Largest queue depth ever observed -- proof that a bounded pool never let
    // the backlog exceed capacity.
    std::size_t max_depth() const {
        std::scoped_lock<std::mutex> lk(mu_);
        return max_depth_;
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock<std::mutex> lk(mu_);
                not_empty_.wait(lk, [this] {
                    return stopping_ || !queue_.empty();
                });
                // Drain semantics: exit only once stopping AND the queue is
                // empty. A worker that finds work still runs it even after
                // stop, so drain loses no task.
                if (queue_.empty()) return;
                job = std::move(queue_.front());
                queue_.pop();
            }
            not_full_.notify_one();  // a slot freed: unblock a backpressured submit
            job();  // runs the packaged_task; it captures result/exception itself
        }
    }

    mutable std::mutex mu_;
    std::condition_variable not_empty_;  // workers wait here for tasks
    std::condition_variable not_full_;   // submitters wait here for a free slot
    std::queue<std::function<void()>> queue_;
    std::vector<std::thread> workers_;
    const std::size_t capacity_;
    bool stopping_ = false;
    std::size_t max_depth_ = 0;
};

// --- Demo 1: fan-out / fan-in -------------------------------------------------
// Submit many value-returning tasks, then fan the futures back in to one sum.
// Proves results cross the thread boundary intact and nothing is lost.
void demo_fan_out_fan_in() {
    std::cout << "Demo 1: fan-out 1000 tasks across 4 workers, fan-in the sum\n";
    ThreadPool pool(4);
    constexpr int kN = 1000;

    std::vector<std::future<long long>> futures;
    futures.reserve(kN);
    for (int i = 0; i < kN; ++i) {
        futures.push_back(pool.submit([i] { return static_cast<long long>(i); }));
    }

    long long sum = 0;
    for (auto& f : futures) sum += f.get();  // blocks until each task has run

    const long long expected = static_cast<long long>(kN) * (kN - 1) / 2;
    std::cout << "  sum=" << sum << " (expected " << expected << ") -> "
              << (sum == expected ? "OK, no lost tasks\n" : "MISMATCH\n");
}

// --- Demo 2: exception propagation --------------------------------------------
// A task throws on a worker thread. packaged_task captures the exception into
// the future; the caller's get() re-throws it on THIS thread.
void demo_exception_propagation() {
    std::cout << "Demo 2: a task throws; the exception surfaces at future.get()\n";
    ThreadPool pool(2);

    std::future<int> good = pool.submit([] { return 21 * 2; });
    std::future<int> bad  = pool.submit([]() -> int {
        throw std::runtime_error("task failed on a worker thread");
    });

    std::cout << "  good.get()=" << good.get() << "\n";
    try {
        int v = bad.get();
        std::cout << "  UNEXPECTED: got " << v << " with no exception\n";
    } catch (const std::exception& e) {
        std::cout << "  caught on caller thread: \"" << e.what() << "\" -> OK\n";
    }
}

// --- Demo 3: drain vs cancel shutdown -----------------------------------------
// One worker is pinned on a gate task while more tasks sit queued. We show that
// drain runs every queued task, while cancel drops the pending ones. The gate
// uses promises (not sleep), so the interleaving is deterministic.
void demo_drain_vs_cancel() {
    std::cout << "Demo 3: drain runs all queued tasks; cancel drops the backlog\n";

    auto run = [](bool drain) -> int {
        ThreadPool pool(1);  // single worker so ordering is deterministic
        std::promise<void> started, release;
        std::future<void> started_f = started.get_future();
        std::shared_future<void> release_f = release.get_future().share();
        std::atomic<int> ran{0};

        // Gate task: signals it is running, then blocks until we release it.
        pool.submit([&started, release_f]() {
            started.set_value();
            release_f.wait();
        });
        started_f.wait();  // guarantee the worker is pinned inside the gate task

        // Five more tasks are now queued behind the gate.
        for (int i = 0; i < 5; ++i) pool.submit([&ran] { ++ran; });

        pool.close(drain);       // set the policy (does NOT join)
        release.set_value();     // let the gate task finish
        pool.join();             // now the worker drains-or-exits, then joins
        return ran.load();
    };

    std::cout << "  drain : queued tasks that ran = " << run(true)
              << " (expected 5)\n";
    std::cout << "  cancel: queued tasks that ran = " << run(false)
              << " (expected 0)\n";
}

// --- Demo 4: backpressure on a bounded queue ----------------------------------
// With a bounded queue, submit() blocks when full, so the backlog can never
// exceed capacity even under a flood of producers. We prove the invariant
// max_depth <= capacity while still processing every task exactly once.
void demo_backpressure() {
    std::cout << "Demo 4: a bounded queue caps the backlog (backpressure)\n";
    constexpr std::size_t kCapacity = 8;
    ThreadPool pool(2, kCapacity);

    constexpr int kProducers = 4;
    constexpr int kPer = 200;
    std::atomic<long long> sum{0};

    std::vector<std::thread> producers;
    for (int p = 0; p < kProducers; ++p) {
        producers.emplace_back([&pool, &sum, p] {
            for (int i = 0; i < kPer; ++i) {
                int value = p * kPer + i;
                // submit() blocks here whenever the queue is full.
                pool.submit([&sum, value] { sum.fetch_add(value); });
            }
        });
    }
    for (auto& t : producers) t.join();

    pool.close(/*drain=*/true);
    pool.join();

    const long long n = static_cast<long long>(kProducers) * kPer;
    const long long expected = n * (n - 1) / 2;
    std::cout << "  processed sum=" << sum.load() << " (expected " << expected
              << "), max queue depth=" << pool.max_depth() << " (cap "
              << kCapacity << ") -> "
              << (sum.load() == expected && pool.max_depth() <= kCapacity
                      ? "OK, backlog stayed bounded\n"
                      : "MISMATCH\n");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 15: A Fixed-Size Thread Pool\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_fan_out_fan_in();
    std::cout << '\n';
    curriculum::demo_exception_propagation();
    std::cout << '\n';
    curriculum::demo_drain_vs_cancel();
    std::cout << '\n';
    curriculum::demo_backpressure();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A thread pool = N long-lived workers + a shared task queue + a\n"
        "     condition variable. It reuses threads instead of spawning one per\n"
        "     task.\n"
        "  2. submit() wraps the callable in std::packaged_task<R()> and returns\n"
        "     its std::future<R>. The future carries BOTH the return value and\n"
        "     any exception across the thread boundary; get() re-throws.\n"
        "  3. packaged_task is move-only, so we store it in a shared_ptr to fit\n"
        "     inside a copyable std::function<void()> job.\n"
        "  4. Shutdown: set stopping_ under the mutex, notify_all so every parked\n"
        "     worker re-checks, then join all workers. Drain finishes the queue;\n"
        "     cancel clears it. Either way you MUST join -- never detach.\n"
        "  5. An unbounded queue has no backpressure and can OOM. A bounded queue\n"
        "     makes submit() block on a not-full CV so a fast producer is\n"
        "     throttled to the pool's throughput. Observed depth never exceeds\n"
        "     capacity.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::jthread — the auto-joining worker type ideal for
//   pool threads that stop cooperatively on a stop_token
//   https://en.cppreference.com/w/cpp/thread/jthread
// - cppreference: std::condition_variable — how idle workers block on an
//   empty task queue and wake when work is enqueued
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.9 —
//   advanced thread management: building and tuning a thread pool
// =============================================================================
