#include <atomic>
#include <condition_variable>
#include <iostream>
#include <mutex>
#include <queue>
#include <string>
#include <thread>
#include <vector>

/*
Day 5: Condition Variables -- Waiting Without Spinning
======================================================

A mutex answers "who may touch this data". It does NOT answer "wait until the
data reaches some state". For that you need a CONDITION VARIABLE (`std::condition
_variable`): a signaling mechanism that lets a thread SLEEP until another thread
tells it "the thing you're waiting for may now be true", without burning CPU.

The naive alternative is a busy-wait / spin loop:

    while (queue.empty()) { }   // BAD: pegs a core doing nothing

That wastes a whole core and adds latency. A condition variable instead parks the
thread in the kernel so it consumes no CPU, and a `notify` wakes it.

The mechanics you MUST get right (this is the whole interview):

  1. The condition variable is always paired with a mutex and a PREDICATE (a
     boolean condition over shared state, e.g. "queue is non-empty"). The waiter
     holds the mutex, checks the predicate, and if false calls
     `cv.wait(lock, pred)`. wait() atomically UNLOCKS the mutex and sleeps; on
     wake it RE-LOCKS and re-checks pred, returning only when pred is true.

  2. Always use the PREDICATE form `wait(lock, pred)`, never the bare
     `wait(lock)`. Two reasons:
       - SPURIOUS WAKEUPS: the OS is allowed to wake a waiter for no reason at
         all. Without re-checking the predicate you'd proceed on a false alarm.
       - LOST WAKEUPS: if a notify happens between your predicate check and your
         wait, a bare wait would sleep forever having missed the signal. Holding
         the mutex around the state change + checking the predicate under the
         same mutex closes that window. The predicate form is literally a
         `while (!pred) wait(lock);` loop, which handles both.

  3. The thread that changes the state does so UNDER THE MUTEX, then calls
     `notify_one()` (wake one waiter) or `notify_all()` (wake all). You may
     notify with the lock held or just after releasing it; you must MUTATE under
     the lock so the waiter can't miss the change.

notify_one vs notify_all -- the THUNDERING HERD: if 200 threads wait and you
`notify_all()`, all 200 wake, all contend for the one mutex, 199 re-check the
predicate, find nothing for them, and sleep again -- wasted wakeups. Prefer
`notify_one()` when a single waiter can handle the event; reserve `notify_all()`
for state changes that genuinely concern every waiter (e.g. "we're shutting
down").

The canonical use is a BOUNDED QUEUE (producer-consumer handoff): producers wait
while it's full, consumers wait while it's empty. We build a correct one.

What you will be able to do after this lesson:
    - Replace a busy-wait with cv.wait(lock, predicate).
    - Explain spurious and lost wakeups and why the predicate loop defeats both.
    - Choose notify_one vs notify_all and describe thundering herd.
    - Implement a bounded producer-consumer queue with two condition variables.

Interview checkpoints:
    - "How does cv.wait(lock, pred) differ from busy-waiting, and why must the
       predicate form be used?"
    - "Explain spurious wakeups / lost wakeups."
    - "notify_one vs notify_all -- what is thundering herd?"
    - "Implement a bounded buffer with only condition_variable + mutex."
*/


namespace curriculum {

// A bounded blocking queue: fixed capacity, thread-safe, blocking on both ends.
// Invariants (all protected by mu_):
//   - items in q_ are FIFO; q_.size() <= capacity_
//   - not_full_  is signaled when a slot frees up (consumer took an item)
//   - not_empty_ is signaled when an item arrives (producer added one)
// Using TWO condition variables (not one) means a producer only wakes consumers
// and vice versa -- no wasted cross-wakeups.
template <class T>
class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

    void push(T value) {
        std::unique_lock<std::mutex> lk(mu_);
        // Wait while full. Predicate form handles spurious/lost wakeups: on wake
        // we re-check q_.size() < capacity_ before proceeding.
        not_full_.wait(lk, [this] { return q_.size() < capacity_; });
        q_.push(std::move(value));
        lk.unlock();               // release before notify -> woken consumer
        not_empty_.notify_one();   // doesn't immediately re-block on our lock
    }

    // Blocks until an item is available, then returns it.
    T pop() {
        std::unique_lock<std::mutex> lk(mu_);
        not_empty_.wait(lk, [this] { return !q_.empty(); });
        T value = std::move(q_.front());
        q_.pop();
        lk.unlock();
        not_full_.notify_one();
        return value;
    }

private:
    std::mutex mu_;
    std::condition_variable not_full_;
    std::condition_variable not_empty_;
    std::queue<T> q_;
    std::size_t capacity_;
};

// --- Demo 1: bounded queue handoff, producers + consumers --------------------
// N producers push a total of kItems; M consumers pop them all. We use a small
// capacity so the queue actually fills and producers must block on not_full_,
// exercising the backpressure path. Correctness check: every item is consumed
// exactly once, so the consumed sum matches the produced sum.
void demo_bounded_queue() {
    std::cout << "Demo 1: bounded producer-consumer queue (capacity 4)\n";
    constexpr int kProducers = 3, kConsumers = 3, kPerProducer = 2000;
    constexpr int kItems = kProducers * kPerProducer;
    BoundedQueue<int> q(4);

    std::atomic<long long> consumed_sum{0};
    std::atomic<int> consumed_count{0};

    std::vector<std::thread> consumers;
    for (int c = 0; c < kConsumers; ++c) {
        consumers.emplace_back([&] {
            // Each consumer pops until it sees the sentinel -1, then exits.
            while (true) {
                int v = q.pop();
                if (v < 0) break;  // shutdown sentinel
                consumed_sum.fetch_add(v, std::memory_order_relaxed);
                consumed_count.fetch_add(1, std::memory_order_relaxed);
            }
        });
    }

    std::vector<std::thread> producers;
    for (int p = 0; p < kProducers; ++p) {
        producers.emplace_back([&, p] {
            for (int i = 0; i < kPerProducer; ++i) q.push(p * kPerProducer + i);
        });
    }
    for (auto& t : producers) t.join();
    // All items are in/through the queue now; send one sentinel per consumer.
    for (int c = 0; c < kConsumers; ++c) q.push(-1);
    for (auto& t : consumers) t.join();

    const long long expected_sum =
        static_cast<long long>(kItems) * (kItems - 1) / 2;
    std::cout << "  produced " << kItems << " items across " << kProducers
              << " producers; " << kConsumers << " consumers drained them\n";
    std::cout << "  consumed_count=" << consumed_count.load()
              << " (expected " << kItems << "), sum=" << consumed_sum.load()
              << " (expected " << expected_sum << ") -> "
              << (consumed_count.load() == kItems &&
                  consumed_sum.load() == expected_sum
                      ? "OK\n" : "MISMATCH\n");
}

// --- Demo 2: busy-wait vs cv.wait, and why the predicate loop is mandatory ----
// We reproduce a LOST WAKEUP in slow motion to justify the predicate. A naive
// waiter that checks 'ready', then (conceptually) sleeps, can miss a notify that
// lands in between. cv.wait(lock, pred) checks pred UNDER the lock and loops, so
// the notify can't slip through. Here the producer sets ready BEFORE the
// consumer waits; the predicate form still returns immediately (no lost wakeup).
void demo_predicate_defeats_lost_wakeup() {
    std::cout << "Demo 2: predicate form defeats spurious & lost wakeups\n";
    std::mutex mu;
    std::condition_variable cv;
    bool ready = false;
    int payload = 0;

    // Producer publishes the result and signals -- possibly BEFORE the consumer
    // reaches wait(). The predicate form tolerates that.
    std::thread producer([&] {
        {
            std::lock_guard<std::mutex> lk(mu);
            payload = 777;
            ready = true;               // state change UNDER the mutex
        }
        cv.notify_one();
    });
    producer.join();                    // ensure the notify already happened

    int got = 0;
    {
        std::unique_lock<std::mutex> lk(mu);
        // Even though the notify is long gone, wait() checks 'ready' first and
        // returns immediately -- no lost wakeup. A bare wait(lk) here would
        // block forever. The predicate also re-checks after any spurious wake.
        cv.wait(lk, [&] { return ready; });
        got = payload;
    }
    std::cout << "  consumer waited AFTER the notify; predicate returned "
              << "immediately, payload=" << got << " (no lost wakeup)\n";
}

// --- Demo 3: notify_one vs notify_all / thundering herd ----------------------
void demo_notify_one_vs_all() {
    std::cout << "Demo 3: notify_one vs notify_all (thundering herd)\n";
    std::cout <<
        "  notify_one(): wake ONE waiter -- use when any single waiter can handle\n"
        "     the event (e.g. one item enqueued -> one consumer). Cheapest.\n"
        "  notify_all(): wake EVERY waiter -- they all contend for the one mutex,\n"
        "     most re-check the predicate, find nothing, and sleep again. That\n"
        "     stampede is the 'thundering herd'. Reserve it for state that truly\n"
        "     concerns all waiters (e.g. a shutdown flag, or a broadcast unblock).\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 5: Condition Variables\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_bounded_queue();
    std::cout << '\n';
    curriculum::demo_predicate_defeats_lost_wakeup();
    std::cout << '\n';
    curriculum::demo_notify_one_vs_all();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A condition variable parks a thread until state changes -- no busy-\n"
        "     wait, no wasted core. It is always paired with a mutex + predicate.\n"
        "  2. Always use wait(lock, pred). It atomically unlocks+sleeps, then re-\n"
        "     locks and re-checks pred -- defeating spurious AND lost wakeups.\n"
        "  3. Change the shared state UNDER the mutex, then notify; otherwise a\n"
        "     waiter can miss the signal (lost wakeup).\n"
        "  4. notify_one wakes one waiter (cheap); notify_all wakes all and risks\n"
        "     a thundering herd. Use notify_all only when all waiters care.\n"
        "  5. A bounded queue with two condition variables (not_full/not_empty) is\n"
        "     the canonical producer-consumer handoff with backpressure.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — wait/notify_one/notify_all
//   and the predicate overload that guards against spurious wakeups
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Rainer Grimm (Modernes C++): "Condition Variables" — how the
//   wait/notify handshake works and why you always pass a predicate
//   https://www.modernescpp.com/index.php/condition-variables/
// - Rainer Grimm: "Be Aware of the Traps of Condition Variables" —
//   lost wakeups and spurious wakeups explained in depth
//   https://www.modernescpp.com/index.php/c-core-guidelines-be-aware-of-the-traps-of-condition-variables/
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 —
//   waiting for events with condition variables
// =============================================================================
