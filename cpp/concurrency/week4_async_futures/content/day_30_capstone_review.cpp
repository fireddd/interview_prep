#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <queue>
#include <stdexcept>
#include <string>
#include <thread>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 30: Week Capstone -- Building a Real Thread Pool
====================================================

This lesson synthesizes the whole async week into one working system: a thread
pool. A "thread pool" is a fixed set of long-lived worker threads that pull work
items off a shared queue. You create the threads once and reuse them for
thousands of tasks, instead of paying the cost of spawning and destroying a
std::thread per task. This is the backbone of almost every server, job runner,
and parallel-compute engine you will ever touch.

Three concepts from this week meet here. (1) A "mutex" (mutual-exclusion lock)
plus a "condition variable" (a way to sleep a thread until another thread signals
that a condition may now be true) build a thread-safe blocking queue: producers
push tasks, idle workers sleep until a task arrives. (2) A "future" is a handle
to a value that will be produced later by some other thread; a "promise" is the
writing end that fills it in. (3) A "packaged_task" glues a callable to a
promise: when you invoke the packaged_task, whatever it returns (or throws) lands
in the associated future automatically. Our submit() wraps your callable in a
packaged_task, hands the task to a worker, and returns the future so you can
fan-out many jobs and later gather their results.

The critical invariant of the queue is: at most one thread mutates the
std::queue at a time, and a worker only reads a task it has exclusively removed.
The mutex enforces that. The condition variables encode two waits: workers wait
for "queue non-empty OR shutting down", and submitters wait for "queue has room
OR shutting down" (a bounded queue gives us backpressure so producers cannot run
away and exhaust memory). Shutdown is cooperative: we set a flag, wake everyone,
and each worker drains any remaining tasks before returning so no submitted work
is silently dropped. Then we join every worker -- never detach, never leak.

When do you reach for which tool? Use a mutex-guarded structure (like this pool's
queue) when operations are coarse and you want simple, obviously-correct code --
it optimizes for clarity and is the right default. Reach for lock-free atomics
only when profiling shows the mutex is the bottleneck and you can tolerate the
extreme difficulty of getting memory-reclamation and ordering right (see the
Treiber stack lesson). Use futures/promises when you care about the *result* of a
unit of work and want to express "do this, give me the answer later" without
hand-rolling signaling. Coroutines (C++20 co_await) are the next step: they let a
single thread suspend and resume many in-flight operations, which wins when work
is I/O-bound (thousands of waits) rather than CPU-bound. Rule of thumb: mutex for
correctness-first shared state, lock-free for throughput under proven contention,
futures for result ownership, coroutines for massive concurrency with low
per-task memory.

What you will be able to do after this lesson:
    - Implement a fixed-size thread pool with a bounded, blocking task queue.
    - Write submit(callable) -> std::future<T> using std::packaged_task.
    - Fan out many tasks and gather their results into an aggregate.
    - Shut a pool down gracefully: drain the queue, then join every worker.
    - Choose between mutex, lock-free, futures, and coroutines with reasons.

Interview checkpoints:
    - "Why packaged_task instead of a raw std::function for the work item?"
    - "What are the two condition-variable predicates and why bounded?"
    - "Walk me through graceful shutdown. How do you guarantee no task is lost
       and no worker is left unjoined?"
    - "Where is the happens-before edge that makes future.get() see the result?"
*/


namespace curriculum {

// Thread-safe line printer. std::syncstream is not always available on libc++,
// so we serialize whole lines behind one mutex to avoid interleaved output.
void logline(const std::string& s) {
    static std::mutex io_mu;
    std::scoped_lock lock(io_mu);
    std::cout << s << '\n';
}

// A fixed-size pool of worker threads draining a bounded, blocking task queue.
class ThreadPool {
public:
    explicit ThreadPool(std::size_t num_workers, std::size_t capacity = 1024)
        : capacity_(capacity) {
        if (num_workers == 0) num_workers = 1;
        workers_.reserve(num_workers);
        for (std::size_t i = 0; i < num_workers; ++i) {
            workers_.emplace_back([this] { worker_loop(); });
        }
    }

    // The pool owns threads; copying it makes no sense.
    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    ~ThreadPool() { shutdown(); }

    // Wrap `f(args...)` in a packaged_task, enqueue a type-erased job that runs
    // it, and hand back the future so the caller can gather the result later.
    template <class F, class... Args>
    auto submit(F&& f, Args&&... args)
        -> std::future<std::invoke_result_t<F, Args...>> {
        using R = std::invoke_result_t<F, Args...>;

        // packaged_task<R()> binds the callable to a promise<R>: invoking it
        // fulfills the future (with the return value, or with any exception).
        // shared_ptr because std::function must be copyable, but packaged_task
        // is move-only; the shared_ptr makes the wrapper copyable.
        auto task = std::make_shared<std::packaged_task<R()>>(
            std::bind(std::forward<F>(f), std::forward<Args>(args)...));
        std::future<R> result = task->get_future();

        {
            std::unique_lock<std::mutex> lock(mu_);
            // Backpressure: block the submitter while the queue is full, unless
            // we are shutting down (then stop accepting work).
            not_full_.wait(lock,
                           [this] { return stopping_ || queue_.size() < capacity_; });
            if (stopping_) {
                throw std::runtime_error("submit() on a stopped ThreadPool");
            }
            queue_.emplace([task] { (*task)(); });
        }
        not_empty_.notify_one();  // wake exactly one idle worker
        return result;
    }

    // Cooperative shutdown: stop accepting, wake all, let workers drain, join.
    void shutdown() {
        {
            std::unique_lock<std::mutex> lock(mu_);
            if (stopping_) return;  // idempotent; safe to call twice
            stopping_ = true;
        }
        not_empty_.notify_all();
        not_full_.notify_all();
        for (auto& w : workers_) {
            if (w.joinable()) w.join();  // never detach: no orphaned threads
        }
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock<std::mutex> lock(mu_);
                // Sleep until there is work OR we are shutting down.
                not_empty_.wait(lock,
                                [this] { return stopping_ || !queue_.empty(); });
                // Drain remaining work even after stop is requested; only exit
                // once the queue is truly empty so no task is dropped.
                if (stopping_ && queue_.empty()) return;
                job = std::move(queue_.front());
                queue_.pop();
            }
            not_full_.notify_one();  // a slot opened; a blocked submitter may go
            job();                   // run outside the lock: workers run in parallel
        }
    }

    std::mutex mu_;
    std::condition_variable not_empty_;  // "queue has a task, or stopping"
    std::condition_variable not_full_;   // "queue has room, or stopping"
    std::queue<std::function<void()>> queue_;
    std::vector<std::thread> workers_;
    std::size_t capacity_;
    bool stopping_ = false;
};

// --- Demo 1: a single task, one future -------------------------------------
// The simplest use: submit one job, block on its future, read the answer.
void demo_single_result() {
    logline("Demo 1: submit one task and get() its future");
    ThreadPool pool(4);
    std::future<int> f = pool.submit([] { return 6 * 7; });
    logline("  answer = " + std::to_string(f.get()) + " (expected 42)");
}

// --- Demo 2: fan-out / fan-in with result aggregation ----------------------
// Submit N independent compute tasks, collect N futures, then gather: sum of
// squares 1^2 + 2^2 + ... + N^2, which has a closed form we check against.
void demo_fanout_gather() {
    logline("Demo 2: fan out N compute tasks, gather futures, aggregate");
    ThreadPool pool(8);
    constexpr int N = 200;

    std::vector<std::future<long long>> futures;
    futures.reserve(N);
    for (int i = 1; i <= N; ++i) {
        futures.push_back(pool.submit(
            [](int x) -> long long { return static_cast<long long>(x) * x; }, i));
    }

    long long sum = 0;
    for (auto& f : futures) sum += f.get();  // fan-in: block on each result

    const long long expected =
        static_cast<long long>(N) * (N + 1) * (2 * N + 1) / 6;
    logline("  sum of squares 1.." + std::to_string(N) + " = " +
            std::to_string(sum) + " (expected " + std::to_string(expected) +
            ") -> " + (sum == expected ? "OK" : "MISMATCH"));
}

// --- Demo 3: every task runs exactly once ----------------------------------
// A common bug in hand-rolled pools is running a task twice (double-pop) or
// zero times (lost wakeup). We prove exactly-once by having each task bump a
// shared atomic counter and checking the total.
void demo_exactly_once() {
    logline("Demo 3: prove every submitted task runs exactly once");
    ThreadPool pool(6);
    constexpr int kTasks = 1000;

    // relaxed is sufficient: we only need the increments to be atomic, not
    // ordered against other data. The happens-before we rely on for the final
    // read comes from future.get() below, which synchronizes with each task's
    // completion, so the load sees all increments.
    std::atomic<int> runs{0};

    std::vector<std::future<void>> futures;
    futures.reserve(kTasks);
    for (int i = 0; i < kTasks; ++i) {
        futures.push_back(pool.submit(
            [&runs] { runs.fetch_add(1, std::memory_order_relaxed); }));
    }
    for (auto& f : futures) f.get();  // ensure all tasks have finished

    logline("  tasks run = " + std::to_string(runs.load()) + " (expected " +
            std::to_string(kTasks) + ") -> " +
            (runs.load() == kTasks ? "OK, exactly once" : "MISMATCH"));

    pool.shutdown();  // explicit graceful shutdown (destructor would also do it)
    logline("  pool shut down: all workers joined, no tasks dropped");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 30: Week Capstone -- Building a Real Thread Pool\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_single_result();
    std::cout << '\n';
    curriculum::demo_fanout_gather();
    std::cout << '\n';
    curriculum::demo_exactly_once();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A thread pool = fixed worker threads + a shared blocking queue.\n"
        "     Create threads once; reuse them for many tasks.\n"
        "  2. mutex + condition_variable build the thread-safe queue. Two waits:\n"
        "     workers wait for non-empty; submitters wait for room (backpressure).\n"
        "  3. submit() wraps the callable in a packaged_task and returns its\n"
        "     future, so invoking the task auto-fulfills the future (value OR\n"
        "     exception). shared_ptr makes the move-only task fit in std::function.\n"
        "  4. Graceful shutdown: set stopping_, notify_all, let workers DRAIN the\n"
        "     queue, then join every worker. Never detach; never drop a task.\n"
        "  5. future.get() establishes the happens-before edge: the gathering\n"
        "     thread sees everything the task wrote before it finished.\n"
        "  6. Choosing tools: mutex = correctness-first shared state; lock-free =\n"
        "     throughput under proven contention; futures = result ownership;\n"
        "     coroutines = massive I/O-bound concurrency at low per-task cost.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::packaged_task -- wraps a callable so its result lands in
//   a future; the unit of work a thread pool queues and its workers run
//   https://en.cppreference.com/w/cpp/thread/packaged_task
// - cppreference: std::jthread -- the auto-joining, cooperatively-cancellable
//   worker thread that makes a pool's shutdown clean and exception-safe
//   https://en.cppreference.com/w/cpp/thread/jthread
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.9 -- building
//   thread pools, submitting tasks that return futures, and work stealing.
// =============================================================================
