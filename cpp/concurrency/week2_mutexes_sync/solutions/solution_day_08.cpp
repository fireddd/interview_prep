// Solution -- Day 8: Bounded Buffer (mutex + two condition variables)
// ===================================================================
// Reference answer for exercises/exercise_day_08.cpp. Standalone: own includes
// and main(). Compile and run:
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_08.cpp -o d8 -pthread && ./d8
//
// The bounded buffer supports concurrent push/pop with backpressure:
//   - push() blocks while the buffer is full   (predicate: size < capacity)
//   - pop()  blocks while the buffer is empty   (predicate: size > 0)
// One mutex guards the queue; two condition variables (not_full_, not_empty_)
// carry no state, they only wake a thread to re-test its predicate under the
// lock. We always wait with the predicate overload, which loops internally and
// so is immune to spurious and stolen wakeups.

#include <cassert>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <queue>
#include <thread>

namespace curriculum {

template <class T>
class BoundedBuffer {
public:
    explicit BoundedBuffer(std::size_t capacity) : capacity_(capacity) {}

    void push(T value) {
        std::unique_lock<std::mutex> lock(mutex_);
        not_full_.wait(lock, [this] { return q_.size() < capacity_; });
        q_.push(std::move(value));
        lock.unlock();
        not_empty_.notify_one();
    }

    T pop() {
        std::unique_lock<std::mutex> lock(mutex_);
        not_empty_.wait(lock, [this] { return !q_.empty(); });
        T value = std::move(q_.front());
        q_.pop();
        lock.unlock();
        not_full_.notify_one();
        return value;
    }

    std::size_t size() {
        std::lock_guard<std::mutex> lock(mutex_);
        return q_.size();
    }

private:
    const std::size_t capacity_;
    std::queue<T> q_;
    std::mutex mutex_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
};

}  // namespace curriculum

// A single-threaded sanity check of FIFO behavior below capacity.
static void test_single_threaded_fifo() {
    curriculum::BoundedBuffer<int> buf(8);
    for (int i = 0; i < 5; ++i) buf.push(i);
    assert(buf.size() == 5);
    for (int i = 0; i < 5; ++i) assert(buf.pop() == i);   // FIFO order
    assert(buf.size() == 0);
}

// Concurrent check: one producer, one consumer, tiny capacity. Equal sum proves
// nothing was lost or duplicated across the buffer.
static void test_no_lost_items() {
    constexpr int kN = 20000;
    curriculum::BoundedBuffer<int> buf(4);

    long long consumed_sum = 0;
    std::thread consumer([&] {
        for (int i = 0; i < kN; ++i) consumed_sum += buf.pop();
    });
    std::thread producer([&] {
        for (int i = 0; i < kN; ++i) buf.push(i);
    });
    producer.join();
    consumer.join();

    const long long expected = static_cast<long long>(kN) * (kN - 1) / 2;
    assert(consumed_sum == expected);
}

// Backpressure: with capacity 2 and a slow consumer, the observed queue length
// must never exceed the capacity -- the producer is blocked, not running ahead.
static void test_backpressure_caps_size() {
    constexpr int kN = 40;
    curriculum::BoundedBuffer<int> buf(2);
    std::size_t max_seen = 0;

    std::thread producer([&] {
        for (int i = 0; i < kN; ++i) {
            buf.push(i);
            std::size_t s = buf.size();
            if (s > max_seen) max_seen = s;
        }
    });
    std::thread consumer([&] {
        volatile long long spin = 0;
        for (int i = 0; i < kN; ++i) {
            (void)buf.pop();
            for (int k = 0; k < 300000; ++k) spin = spin + k;   // slow, no sleep
        }
    });
    producer.join();
    consumer.join();
    assert(max_seen <= 2);
}

int main() {
    test_single_threaded_fifo();
    test_no_lost_items();
    test_backpressure_caps_size();
    std::puts("Day 8 solution: all checks passed.");
    return 0;
}
