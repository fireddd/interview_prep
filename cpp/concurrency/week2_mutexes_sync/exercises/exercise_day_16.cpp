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
Exercise -- Day 16: A Reusable Blocking Queue
=============================================

Problem:
    Finish the bounded BlockingQueue<T> below so that:
      - push(v)   blocks while the queue is full; returns false if closed,
                  true once the item is enqueued.
      - pop()     blocks while empty and open; returns the front item, or
                  std::nullopt once the queue is closed AND drained (eos).
      - try_pop() never blocks; returns std::nullopt if nothing is ready.
      - close()   flips the closed flag and wakes ALL blocked producers and
                  consumers so they re-check and unwind.
    The members are provided. Fill only the TODO blocks. Use two condition
    variables over the one mutex: not_empty_ (consumers) and not_full_
    (producers). Always wait on a predicate in a loop.

    Run this file: it FAILS an assertion until your implementation is correct.
    When every assertion passes it prints "All tests passed."

Quiz:
Q1: After close(), what must pop() return, and in what order?
A1: It must first DRAIN every item already in the queue (FIFO), and only once
    the queue is empty AND closed return the sentinel std::nullopt. That lets a
    consumer's `while (auto v = q.pop())` loop finish without losing items.

Q2: Why notify_all() in close() rather than notify_one()?
A2: Every blocked thread -- N consumers on not_empty_ and any producers on
    not_full_ -- must wake to observe the new closed_ state. notify_one would
    leave the rest blocked forever (a lost-wakeup deadlock at shutdown).

Q3: What is the linearization point of push and of pop?
A3: push linearizes at queue_.push(...) under the lock; pop at queue_.pop()
    under the lock. Because the mutex serializes them, the queue behaves as if
    each op happened atomically at that instant -- i.e. it is linearizable.

Q4: A consumer spins `while (empty()) {}` at 100% CPU. What is the fix?
A4: Replace the spin with cv.wait(lock, pred): the thread releases the lock and
    sleeps (0% CPU) until a producer notifies it, instead of busy-polling.
*/


namespace curriculum {

template <class T>
class BlockingQueue {
public:
    explicit BlockingQueue(std::size_t capacity)
        : capacity_(capacity == 0 ? 1 : capacity) {}

    BlockingQueue(const BlockingQueue&) = delete;
    BlockingQueue& operator=(const BlockingQueue&) = delete;

    // TODO(you): implement push.
    //   unique_lock lk(mu_);
    //   not_full_.wait(lk, [&]{ return closed_ || queue_.size() < capacity_; });
    //   if (closed_) return false;
    //   queue_.push(std::move(value)); lk.unlock(); not_empty_.notify_one();
    //   return true;
    bool push(T value) {
        (void)value;  // remove once you use it
        // WRONG sentinel: pretends the push failed, so push tests fail.
        return false;
    }

    // TODO(you): implement pop (blocking).
    //   unique_lock lk(mu_);
    //   not_empty_.wait(lk, [&]{ return closed_ || !queue_.empty(); });
    //   if (queue_.empty()) return std::nullopt;   // closed and drained
    //   T v = std::move(queue_.front()); queue_.pop();
    //   lk.unlock(); not_full_.notify_one(); return v;
    std::optional<T> pop() {
        // WRONG sentinel: always reports empty, so pop returns nothing.
        return std::nullopt;
    }

    // TODO(you): implement try_pop (non-blocking).
    //   unique_lock lk(mu_);
    //   if (queue_.empty()) return std::nullopt;
    //   T v = std::move(queue_.front()); queue_.pop();
    //   lk.unlock(); not_full_.notify_one(); return v;
    std::optional<T> try_pop() {
        return std::nullopt;
    }

    // TODO(you): implement close.
    //   { scoped_lock lk(mu_); closed_ = true; }
    //   not_empty_.notify_all(); not_full_.notify_all();
    void close() {
        // Stub does nothing -- blocked consumers would never wake (fix this).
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
        assert(!q.try_pop().has_value());  // now empty
    }

    // 2. close() rejects further pushes; pop drains then signals eos.
    {
        BlockingQueue<int> q(4);
        assert(q.push(10));
        assert(q.push(20));
        q.close();
        assert(!q.push(99));  // rejected after close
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
