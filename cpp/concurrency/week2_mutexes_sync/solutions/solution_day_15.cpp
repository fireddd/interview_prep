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
Solution -- Day 15: A Fixed-Size Thread Pool
============================================

Reference implementation for exercise_day_15.cpp. A fixed pool of worker threads
draws tasks from one mutex-guarded queue. submit() wraps the callable in a
std::packaged_task<R()> (stored in a shared_ptr so the move-only task fits inside
a copyable std::function<void()> job) and returns its std::future<R>; the future
carries both the return value and any exception back to the caller. Shutdown sets
the stop flag under the lock, notify_all()s parked workers, and joins them -- the
destructor always drains. See content/day_15_thread_pool.cpp for the fuller
version with bounded-queue backpressure.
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

    template <class F>
    auto submit(F&& f) -> std::future<std::invoke_result_t<F>> {
        using R = std::invoke_result_t<F>;
        auto task = std::make_shared<std::packaged_task<R()>>(std::forward<F>(f));
        std::future<R> fut = task->get_future();
        {
            std::unique_lock<std::mutex> lk(mu_);
            if (stopping_) throw std::runtime_error("submit() on a stopped pool");
            queue_.emplace([task] { (*task)(); });
        }
        not_empty_.notify_one();
        return fut;
    }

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

    void join() {
        for (auto& w : workers_) {
            if (w.joinable()) w.join();
        }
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
                if (queue_.empty()) return;  // stopping and drained -> exit
                job = std::move(queue_.front());
                queue_.pop();
            }
            job();
        }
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
