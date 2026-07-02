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
Solution -- Day 30: Build the Thread Pool
=========================================

Full working reference for exercise_day_30.cpp. A fixed-size thread pool with a
bounded, blocking task queue and submit(callable) -> std::future<T>. The same
tests() as the exercise, here passing.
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

        auto task = std::make_shared<std::packaged_task<R()>>(
            std::bind(std::forward<F>(f), std::forward<Args>(args)...));
        std::future<R> result = task->get_future();

        {
            std::unique_lock<std::mutex> lock(mu_);
            not_full_.wait(lock,
                           [this] { return stopping_ || queue_.size() < capacity_; });
            if (stopping_) {
                throw std::runtime_error("submit() on a stopped ThreadPool");
            }
            queue_.emplace([task] { (*task)(); });
        }
        not_empty_.notify_one();
        return result;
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
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock<std::mutex> lock(mu_);
                not_empty_.wait(lock,
                                [this] { return stopping_ || !queue_.empty(); });
                if (stopping_ && queue_.empty()) return;
                job = std::move(queue_.front());
                queue_.pop();
            }
            not_full_.notify_one();
            job();
        }
    }

    std::mutex mu_;
    std::condition_variable not_empty_;
    std::condition_variable not_full_;
    std::queue<std::function<void()>> queue_;
    std::vector<std::thread> workers_;
    std::size_t capacity_;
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
