#include <cassert>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <queue>
#include <thread>

/*
Exercise - Day 5: Condition Variables (blocking handoff)
========================================================

Problem:
    Implement a thread-safe BlockingQueue<T> in namespace curriculum using ONLY
    std::mutex + std::condition_variable. It is unbounded (grows as needed), but
    pop() must BLOCK when the queue is empty until an item arrives -- no busy-
    waiting, no sleeping.

    Fill in the two cores marked // TODO(you):
      - push(T): append the item under the lock, then wake a waiting popper.
      - pop() -> T: wait on the condition variable with a PREDICATE until the
        queue is non-empty, then remove and return the front item (FIFO).

    The tests() harness below fails until both are correct. Do NOT peek at
    solutions/solution_day_05.cpp until you've tried.

Quiz:
Q1: Why must pop() use the predicate form cv.wait(lock, pred) rather than a bare
    cv.wait(lock)?
A1: A bare wait can return on a SPURIOUS wakeup (OS wakes it for no reason) or
    miss a notify that arrived before it slept (LOST wakeup). The predicate form
    is a `while(!pred) wait(lock);` loop checked under the mutex, defeating both.

Q2: The state change (q_.push) happens under the mutex; why is mutating under the
    lock the part that matters for correctness?
A2: The waiter re-checks its predicate under the same mutex, so if the change is
    made under the lock the waiter cannot check-then-sleep in the gap and miss it.
    The notify itself only needs to reach a thread that is (or becomes) a waiter.

Q3: Why notify_one() here instead of notify_all()?
A3: Each push makes exactly one item available, which exactly one popper can take;
    waking all of them causes a thundering herd where all but one re-sleep.
*/


namespace curriculum {

template <class T>
class BlockingQueue {
public:
    void push(T value) {
        std::unique_lock<std::mutex> lk(mu_);
        // TODO(you): append value to q_ under the lock, then (after unlocking)
        // notify one waiting consumer via not_empty_.
        (void)value;  // remove once implemented
    }

    // Blocks until an item is available, then removes and returns it (FIFO).
    T pop() {
        std::unique_lock<std::mutex> lk(mu_);
        // TODO(you): wait on not_empty_ with a predicate until q_ is non-empty,
        // then move out q_.front(), pop it, and return it.
        (void)lk;
        return T{};  // wrong: returns a default value without waiting for data
    }

private:
    std::mutex mu_;
    std::condition_variable not_empty_;
    std::queue<T> q_;
};

}  // namespace curriculum


static void tests() {
    using curriculum::BlockingQueue;

    // 1) Single-threaded FIFO ordering: push 1,2,3 -> pop 1,2,3.
    {
        BlockingQueue<int> q;
        q.push(1); q.push(2); q.push(3);
        assert(q.pop() == 1);
        assert(q.pop() == 2);
        assert(q.pop() == 3);
    }

    // 2) One producer pushes N, one consumer pops N -- pop() must block until
    //    each item is available. Check both the count and the exact sum.
    {
        BlockingQueue<int> q;
        constexpr int kN = 20000;
        long long consumed_sum = 0;
        int consumed_count = 0;
        std::thread consumer([&] {
            for (int i = 0; i < kN; ++i) {
                consumed_sum += q.pop();
                ++consumed_count;
            }
        });
        std::thread producer([&] {
            for (int i = 0; i < kN; ++i) q.push(i);
        });
        producer.join();
        consumer.join();

        const long long expected = static_cast<long long>(kN) * (kN - 1) / 2;
        assert(consumed_count == kN);
        assert(consumed_sum == expected);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
