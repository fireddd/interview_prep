#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <deque>
#include <mutex>
#include <optional>
#include <thread>
#include <vector>

/*
Exercise - Day 28: Async Structural Patterns
============================================

Problem:
    Implement a bounded blocking queue and use it to build a 3-stage pipeline.
    You must fill in FOUR things (all marked TODO(you)):
      1. BoundedQueue::push  -- the not_full_ wait predicate + the enqueue.
      2. BoundedQueue::pop   -- the not_empty_ wait predicate + the dequeue.
      3. BoundedQueue::close -- set closed_ and wake all blocked threads.
      4. pipeline_sum_of_squares -- wire three threads through two queues.

    The tests below assert that:
      - every item flows through the pipeline exactly once (the sum is exact),
      - the queue's high-water mark never exceeds its capacity (the bound holds).

    The file will FAIL its asserts until your implementation is correct. Do not
    peek at solutions/solution_day_28.cpp until you have tried.

Quiz:
Q1: Why does a bounded blocking queue need TWO condition variables?
A1: A pusher waits for "not full"; a popper waits for "not empty". These are two
    distinct conditions. One CV works but wakes threads that cannot yet make
    progress; two CVs wake exactly the side whose condition just became true.

Q2: What does close() have to do besides setting a flag?
A2: notify_all() on BOTH condition variables. Blocked pushers must wake to see
    they should give up; blocked poppers must wake to observe drained-and-closed
    and return nullopt. Forgetting this deadlocks the shutdown.

Q3: Why use the predicate form cv.wait(lock, pred) instead of a bare wait()?
A3: It loops on the predicate under the lock, so it is immune to spurious
    wakeups and to lost/early notifications. A bare wait() can return with the
    condition still false.

Q4: What is backpressure, and why do we want it?
A4: When the queue is full, push() blocks, so a fast producer is throttled by a
    slow consumer. This caps the number of in-flight items -- and therefore
    memory use and tail latency -- instead of letting work pile up unboundedly.
*/

namespace curriculum {

template <class T>
class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

    bool push(T item) {
        std::unique_lock<std::mutex> lk(mu_);
        // TODO(you): wait on not_full_ until there is room OR the queue is closed.
        // Then, if closed_, return false. Otherwise enqueue, update max_observed_,
        // and notify one waiting popper.
        // Replace the stub below.
        (void)item;
        return false;  // wrong sentinel: nothing is ever enqueued yet
    }

    std::optional<T> pop() {
        std::unique_lock<std::mutex> lk(mu_);
        // TODO(you): wait on not_empty_ until there is an item OR the queue is
        // closed. If the queue is empty (closed and drained) return nullopt.
        // Otherwise dequeue the front, notify one waiting pusher, and return it.
        // Replace the stub below.
        return std::nullopt;  // wrong sentinel: never returns an item yet
    }

    void close() {
        // TODO(you): set closed_ under the lock, then wake ALL blocked threads on
        // BOTH condition variables.
    }

    std::size_t max_observed() const {
        std::lock_guard<std::mutex> lk(mu_);
        return max_observed_;
    }

private:
    mutable std::mutex mu_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
    std::deque<T> q_;
    std::size_t capacity_;
    bool closed_ = false;
    std::size_t max_observed_ = 0;
};

// Emit 1..N through stage1 -> q1 -> stage2(square) -> q2 -> stage3(sum).
// Return the total. cap is the capacity of each internal queue.
inline long long pipeline_sum_of_squares(long long N, std::size_t cap,
                                         std::size_t& out_high_water) {
    // TODO(you): create two BoundedQueue<long long> of capacity cap, launch three
    // threads (emit / square / accumulate), cascade close(), join them, set
    // out_high_water to the max of the two queues' high-water marks, and return
    // the accumulated sum of squares.
    (void)N;
    (void)cap;
    out_high_water = 0;
    return -1;  // wrong sentinel until implemented
}

}  // namespace curriculum

static void tests() {
    using namespace curriculum;

    // 1) Bounded queue basics, single-threaded.
    {
        BoundedQueue<int> q(3);
        assert(q.push(1));
        assert(q.push(2));
        auto a = q.pop();
        assert(a && *a == 1);
        auto b = q.pop();
        assert(b && *b == 2);
        q.close();
        assert(!q.push(9));           // push after close fails
        assert(q.pop() == std::nullopt);  // drained + closed -> nullopt
    }

    // 2) Every item flows through the pipeline exactly once (exact sum), and the
    //    bound is respected.
    {
        const long long N = 2000;
        const std::size_t cap = 8;
        std::size_t hw = 999;
        long long sum = pipeline_sum_of_squares(N, cap, hw);
        const long long expected = N * (N + 1) * (2 * N + 1) / 6;
        assert(sum == expected);      // no lost / duplicated items
        assert(hw <= cap);            // the bound was never exceeded
    }

    // 3) Backpressure: a capacity-1 queue with a fast producer and slow consumer
    //    still never exceeds its bound.
    {
        BoundedQueue<int> q(1);
        const int kItems = 100;
        int consumed = 0;
        std::thread prod([&] {
            for (int i = 0; i < kItems; ++i) q.push(i);
            q.close();
        });
        std::thread cons([&] {
            while (auto v = q.pop()) { (void)*v; ++consumed; }
        });
        prod.join();
        cons.join();
        assert(consumed == kItems);
        assert(q.max_observed() <= 1);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
