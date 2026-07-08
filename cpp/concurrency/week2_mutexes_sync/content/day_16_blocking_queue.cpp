#include <atomic>
#include <condition_variable>
#include <cstddef>
#include <iostream>
#include <mutex>
#include <optional>
#include <queue>
#include <string>
#include <thread>
#include <vector>

/*
Day 16: A Reusable Blocking Queue
=================================

A *blocking queue* is the workhorse of concurrent systems: a FIFO that
producers push into and consumers pop from, where `pop()` on an empty queue
*blocks* the caller until an item arrives instead of returning empty-handed.
It is the channel that connects the two halves of every producer/consumer
pipeline -- a thread pool's task queue (Day 15) is exactly this data structure.

The naive version has a nasty bug. If `pop()` just checks "is the queue empty?"
in a tight loop and retries when it is, the consumer *busy-waits*: it burns one
whole CPU core spinning at 100% while doing zero useful work. The fix is a
`std::condition_variable`: the consumer atomically releases the mutex and goes
to *sleep* inside `cv.wait(lock, pred)`, consuming no CPU, until a producer
`notify`s it. `wait` re-acquires the mutex and re-checks the predicate on
wakeup, which also guards against *spurious wakeups* (the OS may wake a waiter
with no notification) and *lost wakeups* (a notify that races an unlocked
check). Always loop on the predicate; never use a bare `if`.

This queue is *bounded* (a fixed capacity), which adds backpressure symmetric to
Day 15: `push()` on a full queue blocks on a not-full condition variable until a
consumer drains a slot. So we run two condition variables over one mutex:
`not_empty_` (consumers wait) and `not_full_` (producers wait).

The hardest interview question is *end-of-stream*. When producers are done, how
do N blocked consumers learn to stop? Two options: a *poison pill* (push one
sentinel token per consumer) or a `close()` flag on the queue. We use `close()`:
it flips a flag and `notify_all()`s both condition variables so every blocked
thread wakes. After close, `push()` refuses new items (returns false), and
`pop()` first *drains* whatever remains, then returns a sentinel
(`std::nullopt`) so each consumer's `while (auto v = q.pop())` loop exits
cleanly with no lost items and no poison bookkeeping.

Linearizability. Each operation appears to take effect *atomically at one
instant* between its call and return -- its *linearization point*. Here every
such point is a single statement under `mu_`: `push`'s is `queue_.push(...)`,
`pop`'s is `queue_.pop()`, `close`'s is `closed_ = true`. Because the mutex
serializes those points into one total order that matches real time, an outside
observer cannot distinguish this queue from an atomic one. That is what
"linearizable" means, and holding the lock across the state change is what buys
it.

Shared state and its guard:
    - queue_  (the items)    : invariant FIFO order; protected by mu_.
    - closed_ (the eos flag)  : monotonic false->true; protected by mu_.
    - not_empty_ / not_full_  : signal transitions of the above under mu_.

What you will be able to do after this lesson:
    - Implement push / pop(blocking) / try_pop(non-blocking) / close on one mutex.
    - Explain and fix the busy-wait bug with a predicate cv.wait.
    - Make close() wake all blocked threads and drain-then-signal end-of-stream.
    - State the linearization point of each operation and why the lock provides it.

Interview checkpoints:
    - "Implement a bounded blocking queue with push/pop and a close() that wakes
       all blocked threads. What must pop return after close to be safe?"
    - "What makes your queue linearizable? Argue the linearization points."
    - "Consumer spins on an empty queue at 100% CPU -- name the bug and the fix."
*/


namespace curriculum {

// A bounded, thread-safe, closeable FIFO. All state lives under mu_.
template <class T>
class BlockingQueue {
public:
    explicit BlockingQueue(std::size_t capacity)
        : capacity_(capacity == 0 ? 1 : capacity) {}

    BlockingQueue(const BlockingQueue&) = delete;
    BlockingQueue& operator=(const BlockingQueue&) = delete;

    // Blocking push. Blocks while full. Returns false if the queue is closed
    // (the item is not enqueued); true once the item is in the queue.
    bool push(T value) {
        {
            std::unique_lock<std::mutex> lk(mu_);
            not_full_.wait(lk, [this] { return closed_ || queue_.size() < capacity_; });
            if (closed_) return false;
            queue_.push(std::move(value));  // linearization point of push
        }
        not_empty_.notify_one();
        return true;
    }

    // Blocking pop. Blocks while empty and open. Returns the front item, or
    // std::nullopt once the queue is closed AND fully drained (end-of-stream).
    std::optional<T> pop() {
        std::optional<T> out;
        {
            std::unique_lock<std::mutex> lk(mu_);
            not_empty_.wait(lk, [this] { return closed_ || !queue_.empty(); });
            if (queue_.empty()) return std::nullopt;  // closed and drained
            out.emplace(std::move(queue_.front()));
            queue_.pop();  // linearization point of pop
        }
        not_full_.notify_one();
        return out;
    }

    // Non-blocking pop. Returns nullopt immediately if no item is available
    // (whether the queue is open-and-empty or closed-and-empty).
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

    // Signal end-of-stream. Wakes ALL blocked producers and consumers so they
    // re-check their predicates and unwind. Idempotent.
    void close() {
        {
            std::scoped_lock<std::mutex> lk(mu_);
            closed_ = true;  // linearization point of close
        }
        not_empty_.notify_all();
        not_full_.notify_all();
    }

    std::size_t size() const {
        std::scoped_lock<std::mutex> lk(mu_);
        return queue_.size();
    }

private:
    mutable std::mutex mu_;
    std::condition_variable not_empty_;
    std::condition_variable not_full_;
    std::queue<T> queue_;
    const std::size_t capacity_;
    bool closed_ = false;
};

// --- Demo 1: MPMC correctness -- no lost, no duplicated items ------------------
// Many producers push a known set of integers; many consumers pop until the
// end-of-stream sentinel. We prove exactly-once delivery two ways: total count
// and total sum. The small capacity forces real backpressure (push blocks).
void demo_mpmc_no_loss() {
    std::cout << "Demo 1: 4 producers x 5000 items, 4 consumers, capacity 64\n";
    BlockingQueue<int> q(64);

    constexpr int kProducers = 4;
    constexpr int kConsumers = 4;
    constexpr int kPer = 5000;

    std::atomic<long long> consumed_sum{0};
    std::atomic<long long> consumed_count{0};

    std::vector<std::thread> consumers;
    for (int c = 0; c < kConsumers; ++c) {
        consumers.emplace_back([&q, &consumed_sum, &consumed_count] {
            // The canonical consumer loop: pop() returns nullopt only at eos.
            while (auto item = q.pop()) {
                consumed_sum.fetch_add(*item);
                consumed_count.fetch_add(1);
            }
        });
    }

    std::vector<std::thread> producers;
    for (int p = 0; p < kProducers; ++p) {
        producers.emplace_back([&q, p] {
            for (int i = 0; i < kPer; ++i) {
                bool ok = q.push(p * kPer + i);
                if (!ok) return;  // would only happen if closed early
            }
        });
    }

    for (auto& t : producers) t.join();
    q.close();  // producers done: wake every consumer to drain and exit
    for (auto& t : consumers) t.join();

    const long long n = static_cast<long long>(kProducers) * kPer;
    const long long expected_sum = n * (n - 1) / 2;
    std::cout << "  consumed count=" << consumed_count.load() << " (expected " << n
              << "), sum=" << consumed_sum.load() << " (expected " << expected_sum
              << ") -> "
              << (consumed_count.load() == n && consumed_sum.load() == expected_sum
                      ? "OK, exactly-once delivery\n"
                      : "MISMATCH\n");
}

// --- Demo 2: try_pop and post-close drain semantics ---------------------------
// Single-threaded so behavior is exact: try_pop never blocks, and after close
// pop() drains the remainder then returns the sentinel.
void demo_try_pop_and_close() {
    std::cout << "Demo 2: try_pop is non-blocking; pop drains then signals eos\n";
    BlockingQueue<int> q(4);

    std::cout << "  try_pop on empty -> "
              << (q.try_pop().has_value() ? "value" : "nullopt (as expected)") << "\n";

    q.push(10);
    q.push(20);
    q.push(30);
    q.close();  // no more pushes accepted, but 10/20/30 remain

    std::cout << "  push after close -> "
              << (q.push(99) ? "accepted" : "rejected (as expected)") << "\n";

    // After close, pop() drains the three items, then returns nullopt.
    int drained = 0;
    long long sum = 0;
    while (auto v = q.pop()) { ++drained; sum += *v; }
    std::cout << "  drained " << drained << " items, sum=" << sum << " -> "
              << (drained == 3 && sum == 60 ? "OK, drain-then-eos\n" : "MISMATCH\n");
}

// --- Demo 3: the busy-wait bug the condition variable fixes --------------------
// Narrated, not run: a spinning pop() would peg a core. The cv version sleeps.
void demo_busy_wait_bug() {
    std::cout << "Demo 3: why pop() uses cv.wait, not a spin loop\n";
    std::cout <<
        "  BUG (busy-wait):   while (empty) { unlock; /* spin */ lock; }\n"
        "     -> the consumer burns 100% of a CPU core polling, near-zero work\n"
        "        done. This is the 'tight loop, empty queue, 100% CPU' bug.\n"
        "  FIX (block):       cv.wait(lock, [&]{ return closed_ || !empty; });\n"
        "     -> the consumer atomically releases the lock and SLEEPS (0% CPU)\n"
        "        until a producer's notify_one wakes it. wait re-locks and\n"
        "        re-checks the predicate, defeating spurious and lost wakeups.\n"
        "  Rule: always loop on a predicate; a bare 'if' around wait is a bug.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 16: A Reusable Blocking Queue\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_mpmc_no_loss();
    std::cout << '\n';
    curriculum::demo_try_pop_and_close();
    std::cout << '\n';
    curriculum::demo_busy_wait_bug();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A blocking queue is a FIFO where pop() sleeps until an item exists,\n"
        "     connecting producers to consumers with backpressure both ways.\n"
        "  2. Two condition variables over one mutex: not_empty_ (consumers wait)\n"
        "     and not_full_ (producers wait). Always wait on a predicate in a\n"
        "     loop -- guards spurious AND lost wakeups.\n"
        "  3. close() flips a flag and notify_all()s both CVs so every blocked\n"
        "     thread wakes. After close, push() is rejected and pop() drains the\n"
        "     remaining items, THEN returns nullopt -- a clean end-of-stream with\n"
        "     no lost items and no poison-pill bookkeeping.\n"
        "  4. try_pop() never blocks: it returns nullopt when nothing is ready.\n"
        "  5. Linearizable: each op takes effect at one statement under the mutex\n"
        "     (queue_.push / queue_.pop / closed_=true). The lock serializes those\n"
        "     points into a real-time-consistent total order.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — separate not-empty and
//   not-full waits that make a bounded queue block correctly
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.6 —
//   designing lock-based concurrent data structures (a thread-safe queue)
// - Rainer Grimm (Modernes C++): "Condition Variables" — the push/pop
//   wait-notify handshake behind a blocking queue
//   https://www.modernescpp.com/index.php/condition-variables/
// =============================================================================
