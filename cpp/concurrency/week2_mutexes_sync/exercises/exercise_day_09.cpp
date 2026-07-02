// Exercise -- Day 9: Bounded MPMC queue with graceful shutdown
// ============================================================
// Compile:  clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_09.cpp -o d9 -pthread
// Run:      ./d9      (fails an assertion until you implement the TODOs)
//
// PROBLEM
// -------
// Implement BoundedBlockingQueue<T>: one bounded FIFO shared by MANY producers
// and MANY consumers, with a graceful shutdown protocol.
//   - bool push(v): block while full; return true after enqueuing. If the queue
//                   is closed, do NOT enqueue and return false.
//   - optional<T> pop(): block while empty; return the next item. If the queue
//                   is closed AND empty (drained), return nullopt.
//   - void close(): mark the queue closed and wake EVERY blocked thread so
//                   consumers drain remaining items then exit, and blocked
//                   producers return false.
// Use ONE std::mutex, TWO std::condition_variables (not_full_, not_empty_), and
// a bool closed_. Steady-state push/pop use notify_one; close() uses notify_all.
//
// Fill in the three TODO(you) sites. main() runs tests() then prints
// "All tests passed." when correct.
//
// QUIZ (answer before you code)
// -----------------------------
// Q1. With ONE cv shared by producers and consumers, why can notify_one lose a
//     wakeup? How do two cvs fix it?
// A1. notify_one may wake a thread of the wrong kind (e.g. a push wakes another
//     producer, who still can't proceed) while the consumer that could take the
//     item stays asleep -- a lost wakeup / stall. With not_full_ and not_empty_,
//     a push only ever wakes a consumer and a pop only ever wakes a producer, so
//     every signal reaches a thread that can make progress. notify_one is then
//     both correct and cheap.
//
// Q2. What must pop() return after close(), and why must consumers still drain?
// A2. pop() returns a real item as long as one remains, and nullopt only once
//     the queue is closed AND empty. Draining first guarantees in-flight items
//     are consumed exactly once before consumers exit -- no lost work.
//
// Q3. close() flag vs poison pills for stopping N consumers?
// A3. A close() flag is O(1) and needs no head count: one notify_all wakes all N
//     and each sees closed_ and exits after draining. Poison pills need one
//     sentinel per consumer (you must know N) and are easy to lose or
//     double-count under work-stealing/re-queueing. close() is cleaner.
//
// Q4. You call notify_all on 200 waiters every push. What goes wrong?
// A4. The thundering herd: all 200 wake, contend for the one mutex, 199 re-check
//     their predicate, fail, and sleep again -- O(N) wasted wakeups per item.
//     Use two cvs + notify_one so each push wakes exactly one useful consumer;
//     reserve notify_all for the one-shot close() broadcast.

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

    // TODO(you): wait on not_full_ until (size < capacity_ || closed_). If
    // closed_, return false. Otherwise enqueue, unlock, notify_one on
    // not_empty_, return true.
    bool push(T value) {
        (void)value;
        return false;   // stub: wrong sentinel -> the tests below will fail
    }

    // TODO(you): wait on not_empty_ until (!empty || closed_). If the queue is
    // empty (i.e. closed and drained), return nullopt. Otherwise dequeue front,
    // unlock, notify_one on not_full_, return the item.
    std::optional<T> pop() {
        return std::nullopt;   // stub: wrong sentinel -> the tests below will fail
    }

    // TODO(you): set closed_ = true under the lock, then notify_all on BOTH cvs
    // so every blocked producer and consumer wakes to re-test its predicate.
    void close() {
        // stub: does nothing yet -> the tests below will fail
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

// Single-threaded first: catches unimplemented stubs cleanly before any threads.
static void test_basic_semantics() {
    curriculum::BoundedBlockingQueue<int> q(4);
    assert(q.push(10) == true);
    assert(q.push(20) == true);
    auto a = q.pop();
    assert(a.has_value() && *a == 10);      // FIFO
    auto b = q.pop();
    assert(b.has_value() && *b == 20);
    q.close();
    assert(q.push(30) == false);            // rejected after close
    assert(q.pop() == std::nullopt);        // closed and drained
}

static void test_push_after_close_rejected() {
    curriculum::BoundedBlockingQueue<int> q(4);
    assert(q.push(1) == true);
    q.close();
    assert(q.push(2) == false);
    int drained = 0;
    while (auto v = q.pop()) { (void)v; ++drained; }
    assert(drained == 1);
}

static void test_close_wakes_blocked_consumers() {
    curriculum::BoundedBlockingQueue<int> q(4);
    std::vector<int> exited(3, 0);
    std::vector<std::thread> consumers;
    for (int c = 0; c < 3; ++c) {
        consumers.emplace_back([&q, &exited, c] {
            while (auto v = q.pop()) { (void)v; }
            exited[c] = 1;
        });
    }
    q.close();
    for (auto& t : consumers) t.join();
    for (int c = 0; c < 3; ++c) assert(exited[c] == 1);
}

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

static void tests() {
    test_basic_semantics();
    test_push_after_close_rejected();
    test_close_wakes_blocked_consumers();
    test_mpmc_exactly_once();
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
