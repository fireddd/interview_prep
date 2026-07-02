#include <atomic>
#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <future>
#include <mutex>
#include <queue>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise -- Day 30: Build the Thread Pool
=========================================

Problem: finish the two hollow spots in ThreadPool so that submitting work runs
it on a worker thread and returns a std::future for the result.

    1. submit(f, args...): wrap the call in a std::packaged_task<R()>, grab its
       future, enqueue a std::function<void()> that invokes the task (respect the
       bounded capacity via not_full_, and refuse work once stopping_), notify a
       worker, and return the future.
    2. worker_loop(): wait on not_empty_ until (stopping_ || queue non-empty).
       If stopping_ AND the queue is drained, return. Otherwise pop one job,
       release the lock, notify not_full_, and run the job.

The queue, mutex, condition variables, constructor, and shutdown() are provided.
Run this file: the asserts in tests() will FAIL until both stubs are correct.

Quiz:
Q1: Why wrap the callable in std::packaged_task instead of storing it raw?
A1: packaged_task binds the callable to a promise, so invoking it automatically
    fulfills the returned future with the result (or any thrown exception).

Q2: Why is the work item std::function<void()> and not std::packaged_task?
A2: std::function requires a copyable target; packaged_task is move-only. We put
    the packaged_task in a shared_ptr and capture that, making the wrapper
    copyable while the task itself is shared.

Q3: In worker_loop, why must a worker keep draining after stopping_ is set?
A3: To honor already-submitted tasks. Exiting the moment stop is requested would
    silently drop queued work; we only return once the queue is truly empty.

Q4: Why join every worker at shutdown instead of detaching?
A4: Detached threads may still be running when main() ends -> use-after-free of
    the pool's members. Joining guarantees no worker outlives the pool.
*/


namespace curriculum {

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

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;
    ~ThreadPool() { shutdown(); }

    template <class F, class... Args>
    auto submit(F&& f, Args&&... args)
        -> std::future<std::invoke_result_t<F, Args...>> {
        using R = std::invoke_result_t<F, Args...>;

        // TODO(you): make a shared_ptr<std::packaged_task<R()>> from
        //   std::bind(std::forward<F>(f), std::forward<Args>(args)...),
        //   grab its future, then under the lock wait on not_full_ for
        //   (stopping_ || queue_.size() < capacity_), throw if stopping_,
        //   emplace a job [task]{ (*task)(); }, notify_one on not_empty_,
        //   and return the future.
        //
        // Stub below returns a ready future holding a wrong sentinel so tests
        // FAIL loudly (and do NOT hang). Delete it when you implement the above.
        (void)f;
        ((void)args, ...);
        std::promise<R> broken;
        if constexpr (std::is_void_v<R>) {
            broken.set_value();
        } else {
            broken.set_value(R{});  // wrong sentinel (e.g. 0)
        }
        return broken.get_future();
    }

    void shutdown() {
        {
            std::unique_lock<std::mutex> lock(mu_);
            if (stopping_) return;
            stopping_ = true;
        }
        not_empty_.notify_all();
        not_full_.notify_all();
        for (auto& w : workers_) {
            if (w.joinable()) w.join();
        }
    }

private:
    void worker_loop() {
        // TODO(you): loop forever. Under the lock, not_empty_.wait(...) until
        //   (stopping_ || !queue_.empty()). If (stopping_ && queue_.empty())
        //   return. Otherwise move queue_.front() into a local, pop it, unlock,
        //   notify_one on not_full_, and invoke the job.
        //
        // Stub: exit immediately so unimplemented workers do nothing and tests
        // FAIL. Delete this return when you implement the loop.
        return;
    }

    std::mutex mu_;
    std::condition_variable not_empty_;
    std::condition_variable not_full_;
    std::queue<std::function<void()>> queue_;
    std::vector<std::thread> workers_;
    [[maybe_unused]] std::size_t capacity_;  // used once you implement submit()
    bool stopping_ = false;
};

}  // namespace curriculum


static void tests() {
    // 1. Fan-out compute, gather futures, aggregate: sum of squares 1..N.
    {
        curriculum::ThreadPool pool(4);
        constexpr int N = 100;
        std::vector<std::future<long long>> futures;
        for (int i = 1; i <= N; ++i) {
            futures.push_back(pool.submit(
                [](int x) -> long long { return static_cast<long long>(x) * x; },
                i));
        }
        long long sum = 0;
        for (auto& f : futures) sum += f.get();
        const long long expected =
            static_cast<long long>(N) * (N + 1) * (2 * N + 1) / 6;
        assert(sum == expected);
    }

    // 2. Every submitted task runs exactly once.
    {
        curriculum::ThreadPool pool(6);
        constexpr int kTasks = 500;
        std::atomic<int> runs{0};
        std::vector<std::future<void>> futures;
        for (int i = 0; i < kTasks; ++i) {
            futures.push_back(pool.submit(
                [&runs] { runs.fetch_add(1, std::memory_order_relaxed); }));
        }
        for (auto& f : futures) f.get();
        assert(runs.load() == kTasks);
        pool.shutdown();
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
