#include <atomic>
#include <algorithm>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <functional>
#include <future>
#include <mutex>
#include <queue>
#include <thread>
#include <vector>

/*
Solution - Day 38: Thread Pools and Work Distribution
=====================================================
Reference implementation for exercise_day_38.cpp. Standalone; compiles, runs,
prints "All tests passed."
*/

namespace curriculum {

class ThreadPool {
public:
    explicit ThreadPool(unsigned n) {
        for (unsigned i = 0; i < n; ++i)
            workers_.emplace_back([this] { worker_loop(); });
    }
    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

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
            stop_ = true;
        }
        cv_.notify_all();
        for (auto& w : workers_) w.join();
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> task;
            {
                std::unique_lock<std::mutex> lk(mu_);
                cv_.wait(lk, [this] { return stop_ || !tasks_.empty(); });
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

inline bool is_prime(std::uint64_t k) {
    if (k < 2) return false;
    if (k % 2 == 0) return k == 2;
    for (std::uint64_t d = 3; d * d <= k; d += 2)
        if (k % d == 0) return false;
    return true;
}

long parallel_count_primes(ThreadPool& pool, unsigned workers, std::uint64_t N) {
    constexpr std::uint64_t kChunk = 1000;
    std::atomic<std::uint64_t> cursor{2};
    std::vector<std::future<long>> parts;
    for (unsigned i = 0; i < workers; ++i) {
        parts.push_back(pool.submit([&cursor, N] {
            long local = 0;
            for (;;) {
                std::uint64_t lo = cursor.fetch_add(kChunk, std::memory_order_relaxed);
                if (lo >= N) break;
                std::uint64_t hi = std::min<std::uint64_t>(lo + kChunk, N);
                for (std::uint64_t k = lo; k < hi; ++k) local += is_prime(k);
            }
            return local;
        }));
    }
    long total = 0;
    for (auto& f : parts) total += f.get();
    return total;
}

}  // namespace curriculum

static long serial_count_primes(std::uint64_t N) {
    long c = 0;
    for (std::uint64_t k = 2; k < N; ++k) c += curriculum::is_prime(k);
    return c;
}

static void tests() {
    using namespace curriculum;

    {
        ThreadPool pool(4);
        std::atomic<int> done{0};
        std::atomic<long> sum{0};
        for (int i = 1; i <= 50; ++i) {
            pool.submit([i, &done, &sum] {
                sum.fetch_add(static_cast<long>(i) * i, std::memory_order_relaxed);
                done.fetch_add(1, std::memory_order_relaxed);
            });
        }
        auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(5);
        while (done.load() < 50 && std::chrono::steady_clock::now() < deadline)
            std::this_thread::yield();
        assert(done.load() == 50);
        assert(sum.load() == 42925);
    }

    {
        const std::uint64_t N = 200000;
        long expected = serial_count_primes(N);
        ThreadPool pool(4);
        long got = parallel_count_primes(pool, 4, N);
        assert(got == expected);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
