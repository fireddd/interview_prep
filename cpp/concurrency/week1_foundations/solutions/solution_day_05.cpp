#include <cassert>
#include <condition_variable>
#include <cstdio>
#include <mutex>
#include <queue>
#include <thread>

/*
Solution - Day 5: Condition Variables (blocking handoff)
========================================================
Complete reference for exercise_day_05.cpp. Standalone: compiles, runs, and
prints "All tests passed."

BlockingQueue<T>: push() appends under the mutex and notifies one waiter; pop()
blocks on a PREDICATE wait until the queue is non-empty, then removes the front
item (FIFO). Invariant: q_ is FIFO and every access to it is under mu_.
*/


namespace curriculum {

template <class T>
class BlockingQueue {
public:
    void push(T value) {
        std::unique_lock<std::mutex> lk(mu_);
        q_.push(std::move(value));
        lk.unlock();                 // release before notify: the woken consumer
        not_empty_.notify_one();     // does not immediately re-block on our lock
    }

    // Blocks until an item is available, then removes and returns it (FIFO).
    T pop() {
        std::unique_lock<std::mutex> lk(mu_);
        // Predicate form: re-checks !q_.empty() under the lock, so it tolerates
        // spurious wakeups and cannot miss a push (no lost wakeup).
        not_empty_.wait(lk, [this] { return !q_.empty(); });
        T value = std::move(q_.front());
        q_.pop();
        return value;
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
