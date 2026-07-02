// Solution -- Day 9: Bounded MPMC queue with graceful shutdown
// ============================================================
// Reference answer for exercises/exercise_day_09.cpp. Standalone: own includes
// and main(). Compile and run:
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_09.cpp -o d9 -pthread && ./d9
//
// One bounded queue serves M producers and N consumers. Shutdown is graceful:
// close() sets a flag and broadcasts on both cvs; pop() returns nullopt only
// once the queue is closed AND drained, so in-flight items are consumed before
// consumers exit. Two cvs + notify_one keeps the steady-state path free of the
// thundering herd; notify_all is used only for the one-shot close() broadcast.

#include <cassert>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <optional>
#include <queue>
#include <thread>
#include <vector>

namespace curriculum {

template <class T>
class BoundedBlockingQueue {
public:
    explicit BoundedBlockingQueue(std::size_t capacity) : capacity_(capacity) {}

    bool push(T value) {
        std::unique_lock<std::mutex> lock(mutex_);
        not_full_.wait(lock, [this] { return q_.size() < capacity_ || closed_; });
        if (closed_) return false;
        q_.push(std::move(value));
        lock.unlock();
        not_empty_.notify_one();
        return true;
    }

    std::optional<T> pop() {
        std::unique_lock<std::mutex> lock(mutex_);
        not_empty_.wait(lock, [this] { return !q_.empty() || closed_; });
        if (q_.empty()) return std::nullopt;   // closed and drained
        T value = std::move(q_.front());
        q_.pop();
        lock.unlock();
        not_full_.notify_one();
        return value;
    }

    void close() {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            closed_ = true;
        }
        not_full_.notify_all();
        not_empty_.notify_all();
    }

private:
    const std::size_t capacity_;
    std::queue<T> q_;
    bool closed_ = false;
    std::mutex mutex_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
};

}  // namespace curriculum

// MPMC exactly-once delivery: equal count and equal sum over distinct values
// prove no item was lost or duplicated across all producers/consumers.
static void test_mpmc_exactly_once() {
    constexpr int kProducers = 4;
    constexpr int kConsumers = 3;
    constexpr int kPer = 5000;
    curriculum::BoundedBlockingQueue<long long> q(16);

    std::vector<std::thread> producers;
    for (int p = 0; p < kProducers; ++p) {
        producers.emplace_back([&q, p] {
            for (int i = 0; i < kPer; ++i)
                q.push(static_cast<long long>(p) * kPer + i);
        });
    }
    std::vector<long long> counts(kConsumers, 0), sums(kConsumers, 0);
    std::vector<std::thread> consumers;
    for (int c = 0; c < kConsumers; ++c) {
        consumers.emplace_back([&q, &counts, &sums, c] {
            while (auto v = q.pop()) { counts[c] += 1; sums[c] += *v; }
        });
    }
    for (auto& t : producers) t.join();
    q.close();
    for (auto& t : consumers) t.join();

    long long total_count = 0, total_sum = 0;
    for (int c = 0; c < kConsumers; ++c) { total_count += counts[c]; total_sum += sums[c]; }
    const long long n = static_cast<long long>(kProducers) * kPer;
    assert(total_count == n);
    assert(total_sum == n * (n - 1) / 2);
}

// push() after close() must be rejected (return false) and not enqueued.
static void test_push_after_close_rejected() {
    curriculum::BoundedBlockingQueue<int> q(4);
    assert(q.push(1) == true);
    q.close();
    assert(q.push(2) == false);
    int drained = 0;
    while (auto v = q.pop()) { (void)v; ++drained; }
    assert(drained == 1);            // only the pre-close item survived
    assert(q.pop() == std::nullopt); // stays drained+closed
}

// close() must wake consumers blocked on an empty queue so they exit, not hang.
static void test_close_wakes_blocked_consumers() {
    curriculum::BoundedBlockingQueue<int> q(4);
    std::vector<std::thread> consumers;
    std::vector<int> exited(3, 0);
    for (int c = 0; c < 3; ++c) {
        consumers.emplace_back([&q, &exited, c] {
            while (auto v = q.pop()) { (void)v; }
            exited[c] = 1;           // reached only after pop() returns nullopt
        });
    }
    q.close();                       // no items ever pushed; close must unblock all
    for (auto& t : consumers) t.join();
    for (int c = 0; c < 3; ++c) assert(exited[c] == 1);
}

int main() {
    test_mpmc_exactly_once();
    test_push_after_close_rejected();
    test_close_wakes_blocked_consumers();
    std::puts("Day 9 solution: all checks passed.");
    return 0;
}
