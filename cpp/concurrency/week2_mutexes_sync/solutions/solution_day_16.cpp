#include <atomic>
#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <optional>
#include <queue>
#include <thread>
#include <vector>

/*
Solution -- Day 16: A Reusable Blocking Queue
=============================================

Reference implementation for exercise_day_16.cpp. A bounded, closeable FIFO with
all state under one mutex and two condition variables: not_empty_ (consumers
wait) and not_full_ (producers wait). pop() blocks until an item exists or the
queue is closed; after close() it drains the remaining items FIFO and then
returns std::nullopt so a consumer's `while (auto v = q.pop())` loop exits
cleanly. close() notify_all()s both CVs so every blocked thread wakes. See
content/day_16_blocking_queue.cpp for the full discussion of linearization
points and the busy-wait bug this design avoids.
*/


namespace curriculum {

template <class T>
class BlockingQueue {
public:
    explicit BlockingQueue(std::size_t capacity)
        : capacity_(capacity == 0 ? 1 : capacity) {}

    BlockingQueue(const BlockingQueue&) = delete;
    BlockingQueue& operator=(const BlockingQueue&) = delete;

    bool push(T value) {
        {
            std::unique_lock<std::mutex> lk(mu_);
            not_full_.wait(lk, [this] { return closed_ || queue_.size() < capacity_; });
            if (closed_) return false;
            queue_.push(std::move(value));
        }
        not_empty_.notify_one();
        return true;
    }

    std::optional<T> pop() {
        std::optional<T> out;
        {
            std::unique_lock<std::mutex> lk(mu_);
            not_empty_.wait(lk, [this] { return closed_ || !queue_.empty(); });
            if (queue_.empty()) return std::nullopt;  // closed and drained
            out.emplace(std::move(queue_.front()));
            queue_.pop();
        }
        not_full_.notify_one();
        return out;
    }

    std::optional<T> try_pop() {
        std::optional<T> out;
        {
            std::unique_lock<std::mutex> lk(mu_);
            if (queue_.empty()) return std::nullopt;
            out.emplace(std::move(queue_.front()));
            queue_.pop();
        }
        not_full_.notify_one();
        return out;
    }

    void close() {
        {
            std::scoped_lock<std::mutex> lk(mu_);
            closed_ = true;
        }
        not_empty_.notify_all();
        not_full_.notify_all();
    }

private:
    mutable std::mutex mu_;
    std::condition_variable not_empty_;
    std::condition_variable not_full_;
    std::queue<T> queue_;
    const std::size_t capacity_;
    bool closed_ = false;
};

}  // namespace curriculum


static void tests() {
    using curriculum::BlockingQueue;

    // 1. Single-threaded FIFO + try_pop behavior.
    {
        BlockingQueue<int> q(4);
        assert(q.push(1));
        assert(q.push(2));
        assert(q.push(3));
        auto a = q.pop();
        assert(a.has_value() && *a == 1);
        auto b = q.pop();
        assert(b.has_value() && *b == 2);
        auto c = q.try_pop();
        assert(c.has_value() && *c == 3);
        assert(!q.try_pop().has_value());
    }

    // 2. close() rejects further pushes; pop drains then signals eos.
    {
        BlockingQueue<int> q(4);
        assert(q.push(10));
        assert(q.push(20));
        q.close();
        assert(!q.push(99));
        int count = 0;
        long long sum = 0;
        while (auto v = q.pop()) { ++count; sum += *v; }
        assert(count == 2 && sum == 30);
    }

    // 3. MPMC: exactly-once delivery under contention.
    {
        BlockingQueue<int> q(32);
        constexpr int kProducers = 2;
        constexpr int kConsumers = 2;
        constexpr int kPer = 1000;
        std::atomic<long long> got_sum{0};
        std::atomic<long long> got_count{0};

        std::vector<std::thread> consumers;
        for (int c = 0; c < kConsumers; ++c) {
            consumers.emplace_back([&] {
                while (auto v = q.pop()) {
                    got_sum.fetch_add(*v);
                    got_count.fetch_add(1);
                }
            });
        }
        std::vector<std::thread> producers;
        for (int p = 0; p < kProducers; ++p) {
            producers.emplace_back([&, p] {
                for (int i = 0; i < kPer; ++i) q.push(p * kPer + i);
            });
        }
        for (auto& t : producers) t.join();
        q.close();
        for (auto& t : consumers) t.join();

        const long long n = static_cast<long long>(kProducers) * kPer;
        assert(got_count.load() == n);
        assert(got_sum.load() == n * (n - 1) / 2);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
