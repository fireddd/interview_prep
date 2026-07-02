#include <atomic>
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
Exercise - Day 38: Thread Pools and Work Distribution
=====================================================

Problem: implement a thread pool and use it to parallelize a reduction.

    1. ThreadPool
         ThreadPool(unsigned n)   start n worker threads
         submit(f) -> future      queue callable f, return a future for f()
         ~ThreadPool()            stop cleanly: run every queued task, then join
       Workers block on a condition_variable until a task arrives or stop is set.
       No queued task may be dropped at shutdown.

    2. parallel_count_primes(pool, workers, N)
         Count primes in [2, N) using the pool. Split the work into small chunks
         claimed via a shared std::atomic<uint64_t> cursor so the load balances;
         each worker keeps a LOCAL partial count and you sum the partials at the
         end. Must equal the single-threaded count.

Fill in every TODO(you). tests() fails (assert) until correct. The pool test
polls with a timeout, so unimplemented stubs fail fast instead of hanging.

Quiz:
Q1: How should you size a thread pool for CPU-bound work, and what goes wrong if
    it is bigger?
A1: Roughly std::thread::hardware_concurrency() (one worker per hardware thread).
    More workers than cores causes oversubscription: threads context-switch and
    fight over cores, adding overhead without adding parallelism.

Q2: How do you shut a pool down without losing queued tasks?
A2: Set a stop flag under the lock, notify all workers, and join them; each
    worker keeps running queued tasks and only exits when stop is set AND the
    queue is empty. Nothing is dropped.

Q3: Why give each worker a local partial and merge once, instead of every worker
    incrementing one shared std::atomic accumulator?
A3: A shared atomic on the hot path serializes every increment (cache-line
    ping-pong / contention). Local accumulation touches thread-private memory at
    full speed; the single final merge is negligible.

Q4: You partition 10k items into N equal ranges but throughput plateaus at 4 of
    16 cores. Name likely causes.
A4: Load imbalance (a few heavy ranges straggle), false sharing of per-worker
    state, oversubscription, memory-bandwidth saturation, or a shared lock.
*/

namespace curriculum {

class ThreadPool {
public:
    explicit ThreadPool(unsigned n) {
        // TODO(you): launch n worker threads, each running worker_loop().
        (void)n;
    }
    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    template <class F>
    auto submit(F f) -> std::future<decltype(f())> {
        using R = decltype(f());
        auto task = std::make_shared<std::packaged_task<R()>>(std::move(f));
        std::future<R> fut = task->get_future();
        // TODO(you): under the lock, push a []{ (*task)(); } wrapper onto tasks_,
        // then notify one worker.
        (void)task;
        return fut;
    }

    ~ThreadPool() {
        // TODO(you): set stop_ under the lock, notify all workers, join them.
    }

private:
    void worker_loop() {
        // TODO(you): loop: wait until stop_ || !tasks_.empty(); if stop_ and the
        // queue is empty, return; else pop one task and run it (outside the lock).
        (void)stop_;   // remove once you reference stop_ in the real loop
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
    // TODO(you): use a shared std::atomic<uint64_t> cursor starting at 2. Submit
    // `workers` tasks; each repeatedly claims a chunk [lo, lo+chunk) via
    // cursor.fetch_add, counts primes locally, and returns its partial. Sum the
    // partials from the futures and return the total.
    (void)pool; (void)workers; (void)N;
    return -1;
}

}  // namespace curriculum

static long serial_count_primes(std::uint64_t N) {
    long c = 0;
    for (std::uint64_t k = 2; k < N; ++k) c += curriculum::is_prime(k);
    return c;
}

static void tests() {
    using namespace curriculum;

    // 1. Pool runs every submitted task. We poll an atomic with a timeout so an
    //    unimplemented pool fails the assert quickly instead of blocking forever.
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
        assert(done.load() == 50);      // every task ran
        assert(sum.load() == 42925);    // sum of i*i for i=1..50
    }

    // 2. Parallel prime count matches the single-threaded count exactly.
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
