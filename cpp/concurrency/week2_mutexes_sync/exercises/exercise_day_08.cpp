// Exercise -- Day 8: Bounded Buffer (mutex + two condition variables)
// ===================================================================
// Compile:  clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_08.cpp -o d8 -pthread
// Run:      ./d8      (fails an assertion until you implement the TODOs)
//
// PROBLEM
// -------
// Implement BoundedBuffer<T>: a thread-safe, fixed-capacity FIFO with
// backpressure. It must support concurrent producers and consumers.
//   - push(v): if the buffer is FULL, block until a consumer makes room, then
//              enqueue v.
//   - pop():   if the buffer is EMPTY, block until a producer supplies an item,
//              then dequeue and return it.
// Use exactly ONE std::mutex and TWO std::condition_variables (not_full_,
// not_empty_). No busy-waiting. No sleeping. Threads must never lose or
// duplicate an item.
//
// Fill in the four TODO(you) sites. main() runs tests() then prints
// "All tests passed." when your implementation is correct.
//
// QUIZ (answer before you code -- these are exactly what interviewers probe)
// -------------------------------------------------------------------------
// Q1. What are the two predicates, and which cv and which operation owns each?
// A1. not_full_ has predicate (q_.size() < capacity_): producers wait on it,
//     pop() signals it after freeing a slot. not_empty_ has predicate
//     (!q_.empty()): consumers wait on it, push() signals it after adding.
//
// Q2. Why wait in a while-loop on the predicate instead of a bare `if`?
// A2. Two reasons. (a) Spurious wakeup: the OS may wake a waiter with no signal,
//     so the condition can still be false. (b) Stolen wakeup: with several
//     waiters, another thread may consume the slot/item between your wakeup and
//     your reacquiring the lock. cv.wait(lock, pred) IS that while-loop -- it
//     re-checks pred under the lock every wakeup and only returns when true.
//
// Q3. A consumer does `while(q.empty()){ unlock(); lock(); }` instead of waiting
//     on a cv. Symptom? Name and fix.
// A3. Busy-wait: it re-checks an empty queue in a tight loop at ~100% CPU with
//     near-zero throughput, and starves the producer that needs the core. Fix:
//     not_empty_.wait(lock, [&]{ return !q_.empty(); }) -- sleep at 0% CPU until
//     a producer's notify wakes it.
//
// Q4. Why notify AFTER unlocking the mutex?
// A4. If you notify while still holding the lock, the woken thread wakes only to
//     immediately block on the mutex you still hold, then sleeps and wakes again
//     (a needless sleep/wake bounce). Unlock first, then notify.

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

    // TODO(you): Block on not_full_ until (q_.size() < capacity_) using the
    // predicate overload of wait(). Then enqueue value, unlock, and
    // notify_one() on not_empty_.
    void push(T value) {
        (void)value;   // stub: does nothing yet -> the tests below will fail
    }

    // TODO(you): Block on not_empty_ until (!q_.empty()) using the predicate
    // overload of wait(). Then dequeue the front, unlock, notify_one() on
    // not_full_, and return the item.
    T pop() {
        return T{};    // stub: wrong sentinel -> the tests below will fail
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

static void test_single_threaded_fifo() {
    curriculum::BoundedBuffer<int> buf(8);
    for (int i = 0; i < 5; ++i) buf.push(i);
    assert(buf.size() == 5);
    for (int i = 0; i < 5; ++i) assert(buf.pop() == i);
    assert(buf.size() == 0);
}

static void test_no_lost_items() {
    constexpr int kN = 20000;
    curriculum::BoundedBuffer<int> buf(4);
    long long consumed_sum = 0;
    std::thread consumer([&] { for (int i = 0; i < kN; ++i) consumed_sum += buf.pop(); });
    std::thread producer([&] { for (int i = 0; i < kN; ++i) buf.push(i); });
    producer.join();
    consumer.join();
    const long long expected = static_cast<long long>(kN) * (kN - 1) / 2;
    assert(consumed_sum == expected);
}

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
            for (int k = 0; k < 300000; ++k) spin = spin + k;
        }
    });
    producer.join();
    consumer.join();
    assert(max_seen <= 2);
}

static void tests() {
    test_single_threaded_fifo();
    test_no_lost_items();
    test_backpressure_caps_size();
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
