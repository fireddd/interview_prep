#include <atomic>
#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <functional>
#include <future>
#include <memory>
#include <mutex>
#include <queue>
#include <stdexcept>
#include <thread>
#include <type_traits>
#include <vector>

/*
Exercise -- Day 15: A Fixed-Size Thread Pool
============================================

Problem:
    Finish the ThreadPool below so that:
      - submit(callable) enqueues the work and returns a std::future<R> that
        yields the callable's result -- or re-throws its exception -- when the
        worker eventually runs it. (Hint: std::packaged_task<R()>.)
      - worker_loop() is the body each worker thread runs: block until a task is
        available or the pool is stopping, then run one task and repeat. On a
        drain shutdown it must finish every queued task before exiting.
    The scaffolding (members, constructor that launches the workers, close(),
    join(), and the destructor) is provided. Fill only the two TODO blocks.

    Run this file: it FAILS an assertion until your implementation is correct.
    When every assertion passes it prints "All tests passed."

Quiz:
Q1: Why wrap the task in std::packaged_task instead of a bare std::function?
A1: packaged_task binds the call to a std::future, capturing the RETURN VALUE
    and any EXCEPTION so the caller's future.get() can surface both across the
    thread boundary. A bare std::function<void()> discards the result.

Q2: packaged_task is move-only; a std::function must be copyable. How do you
    store one inside the queue of std::function<void()> jobs?
A2: Wrap it in a std::shared_ptr and capture the shared_ptr by value in the job
    lambda: [task]{ (*task)(); }. The shared_ptr is copyable.

Q3: What is the worker's wait predicate, and why can it not be a bare `if`?
A3: cv.wait(lock, [&]{ return stopping_ || !queue_.empty(); }). It must loop
    (which wait(pred) does) to survive spurious wakeups and to re-check after a
    notify_all races another worker that already took the task.

Q4: Drain vs cancel shutdown -- what is the difference?
A4: Drain finishes every queued task before workers exit; cancel discards the
    pending queue and keeps only tasks already running. Both set the stop flag,
    notify_all, and JOIN every worker (never detach -- that leaks threads).
*/


namespace curriculum {

class ThreadPool {
public:
    explicit ThreadPool(std::size_t num_threads) {
        if (num_threads == 0) num_threads = 1;
        workers_.reserve(num_threads);
        for (std::size_t i = 0; i < num_threads; ++i) {
            workers_.emplace_back([this] { worker_loop(); });
        }
    }

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    ~ThreadPool() {
        close(/*drain=*/true);
        join();
    }

    // TODO(you): implement submit.
    //   1. using R = std::invoke_result_t<F>;
    //   2. make a std::shared_ptr<std::packaged_task<R()>> from f.
    //   3. grab its future BEFORE enqueuing.
    //   4. under mu_: if stopping_ throw; else queue_.emplace([task]{ (*task)(); }).
    //   5. notify_one on not_empty_ and return the future.
    template <class F>
    auto submit(F&& f) -> std::future<std::invoke_result_t<F>> {
        using R = std::invoke_result_t<F>;
        (void)f;  // remove once you use f
        // WRONG sentinel: returns a default-constructed result without ever
        // running the task, so the value/exception tests fail until you fix it.
        std::promise<R> p;
        p.set_value(R{});
        return p.get_future();
    }

    // Provided: set the stop policy and wake everyone. Never joins here.
    void close(bool drain) {
        {
            std::unique_lock<std::mutex> lk(mu_);
            if (stopping_) return;
            stopping_ = true;
            if (!drain) {
                std::queue<std::function<void()>> empty;
                std::swap(queue_, empty);
            }
        }
        not_empty_.notify_all();
    }

    // Provided: join every worker (idempotent).
    void join() {
        for (auto& w : workers_) {
            if (w.joinable()) w.join();
        }
    }

private:
    // TODO(you): implement the worker loop.
    //   for (;;) {
    //     std::function<void()> job;
    //     { unique_lock lk(mu_);
    //       not_empty_.wait(lk, [&]{ return stopping_ || !queue_.empty(); });
    //       if (queue_.empty()) return;          // stopping and drained -> exit
    //       job = std::move(queue_.front()); queue_.pop(); }
    //     job();
    //   }
    void worker_loop() {
        // Stub: exit immediately (runs no tasks). Replace with the loop above.
        return;
    }

    std::mutex mu_;
    std::condition_variable not_empty_;
    std::queue<std::function<void()>> queue_;
    std::vector<std::thread> workers_;
    bool stopping_ = false;
};

}  // namespace curriculum


static void tests() {
    using curriculum::ThreadPool;

    // 1. Fan-out / fan-in: every task's value comes back intact.
    {
        ThreadPool pool(4);
        std::vector<std::future<int>> fs;
        int expected = 0;
        for (int i = 0; i < 100; ++i) {
            fs.push_back(pool.submit([i] { return i; }));
            expected += i;
        }
        int sum = 0;
        for (auto& f : fs) sum += f.get();
        assert(sum == expected);
    }

    // 2. A throwing task surfaces its exception at future.get().
    {
        ThreadPool pool(2);
        std::future<int> fut = pool.submit([]() -> int {
            throw std::runtime_error("boom");
        });
        bool threw = false;
        try {
            (void)fut.get();
        } catch (const std::exception&) {
            threw = true;
        }
        assert(threw);
    }

    // 3. Drain shutdown runs every queued task before join() returns.
    {
        ThreadPool pool(2);
        std::atomic<int> ran{0};
        for (int i = 0; i < 50; ++i) {
            pool.submit([&ran] { ran.fetch_add(1); return 0; });
        }
        pool.close(/*drain=*/true);
        pool.join();
        assert(ran.load() == 50);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
