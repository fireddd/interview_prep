#include <condition_variable>
#include <iostream>
#include <mutex>
#include <queue>
#include <string>
#include <thread>

/*
Day 8: The Producer-Consumer Problem (Bounded Buffer)
=====================================================

A producer thread makes items; a consumer thread uses them. They run at
different, unpredictable speeds. If the producer is faster it will pile up an
unbounded backlog and eventually exhaust memory; if the consumer is faster it
will spin, finding nothing to do. The classic fix is a *bounded buffer*: a
fixed-capacity queue that sits between them. When it is full the producer must
wait; when it is empty the consumer must wait. That waiting -- a slow consumer
forcing a fast producer to pause -- is called *backpressure*, and it is the
whole point. It bounds memory and couples the two sides' throughput.

The naive way to "wait" is to loop checking a flag (busy-waiting): `while
(full) {}`. That burns a whole CPU core doing nothing and, on a real machine,
starves the very thread you are waiting for. The correct tool is a *condition
variable* (`std::condition_variable`, "cv" from here on): a thread can atomically
release a mutex and go to sleep until another thread wakes it. No CPU is spent
while waiting. A cv never holds state of its own -- it is only a wakeup bell.
The real state (how many items are in the queue) lives in ordinary variables
that the mutex protects. You always pair a cv with (a) a mutex and (b) a boolean
*predicate* over the shared state that says "I may proceed now."

A bounded buffer needs TWO distinct wait conditions, so we use two cvs:

    not_full_  -- "there is room to push."   Predicate: size < capacity.
                  Producers wait on this; a consumer signals it after a pop.
    not_empty_ -- "there is an item to pop." Predicate: size > 0.
                  Consumers wait on this; a producer signals it after a push.

The single most important rule of cvs: **wait in a `while` loop on the
predicate, never a bare `if`.** Two independent reasons. (1) *Spurious wakeups*:
the OS is permitted to wake a waiter with no signal at all, so you must re-check
before trusting the world. (2) *Stolen wakeups*: with several waiters, another
thread may grab the slot between your wakeup and your reacquiring the lock, so
the condition you were promised is already false again. `cv.wait(lock, pred)` is
exactly the loop `while (!pred()) cv.wait(lock);` written for you -- it re-checks
`pred` under the lock every time it wakes and only returns when `pred` is true.
That is why we prefer the predicate overload.

What you will be able to do after this lesson:
    - Implement a bounded buffer with one mutex and two condition variables.
    - State the not_full / not_empty predicates and wire each cv to the right one.
    - Explain why you loop on the predicate (spurious + stolen wakeups).
    - Show backpressure: producers block when full, consumers block when empty,
      with zero busy-waiting, and prove no item is lost or duplicated.

Interview checkpoints:
    - "Implement a bounded buffer with only condition variables -- no semaphores.
       Show the not_full/not_empty predicates." (Optiver/IMC)
    - "Why re-check the condition in a `while` after `wait()` returns? What is a
       spurious wakeup and how does `wait(lock, pred)` protect you?" (Jane Street)
    - "Design producer-consumer with backpressure. What happens to producers when
       the buffer is full, and how do you avoid busy-waiting?" (SIG)
    - "Consumer wakes, sees empty queue, sleeps again in a tight loop at 100% CPU
       with ~0 throughput. Name the bug and the cv fix." (Alphagrep)
*/

namespace curriculum {

// A thread-safe bounded buffer of T. Capacity is fixed at construction.
//
// Shared state and its guardian:
//   q_       : the FIFO of items.            invariant: q_.size() <= capacity_.
//   mutex_   : the ONE lock protecting q_.   Every read/write of q_ holds it.
//   not_full_ / not_empty_ : cvs (wakeup bells), NOT state. They carry no data;
//              they only wake threads to re-test a predicate over q_.size().
template <class T>
class BoundedBuffer {
public:
    explicit BoundedBuffer(std::size_t capacity) : capacity_(capacity) {}

    // Push one item. If the buffer is full, BLOCK (sleep, no CPU) until a
    // consumer makes room. This blocking is the backpressure.
    void push(T value) {
        std::unique_lock<std::mutex> lock(mutex_);
        // Sleep until "not full". The lambda is the predicate; wait re-checks it
        // under the lock on every wakeup, defeating spurious/stolen wakeups.
        not_full_.wait(lock, [this] { return q_.size() < capacity_; });
        q_.push(std::move(value));
        // We just created an item -> a waiting consumer can now proceed.
        // Unlock BEFORE notifying so the woken consumer doesn't immediately
        // block on the mutex we still hold (avoids a needless sleep/wake bounce).
        lock.unlock();
        not_empty_.notify_one();
    }

    // Pop one item. If empty, BLOCK until a producer supplies one.
    T pop() {
        std::unique_lock<std::mutex> lock(mutex_);
        not_empty_.wait(lock, [this] { return !q_.empty(); });
        T value = std::move(q_.front());
        q_.pop();
        // We just freed a slot -> a waiting producer can now proceed.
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
    std::condition_variable not_full_;   // signalled by pop(): a slot opened.
    std::condition_variable not_empty_;  // signalled by push(): an item arrived.
};

// --- Demo 1: one producer, one consumer, verify nothing is lost --------------
// The producer pushes 0..N-1; the consumer pops N items and sums them. If the
// buffer neither loses nor duplicates an item, the sum must equal 0+1+...+(N-1).
void demo_no_lost_items() {
    std::cout << "Demo 1: 1 producer + 1 consumer, capacity 4, verify sum\n";
    constexpr int kN = 10000;
    BoundedBuffer<int> buf(4);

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
    std::cout << "  consumed sum=" << consumed_sum << " expected=" << expected
              << " -> " << (consumed_sum == expected ? "OK, no lost/dup items\n"
                                                     : "MISMATCH\n");
}

// --- Demo 2: backpressure made visible ---------------------------------------
// A fast producer feeds a deliberately slow consumer through a tiny capacity-2
// buffer. Because the consumer drains slowly, the buffer stays full and the
// producer is forced to BLOCK inside push() -- it can never run ahead. We prove
// this by watching size(): it never exceeds the capacity. No busy-waiting: the
// blocked producer is asleep on the cv, not spinning.
void demo_backpressure() {
    std::cout << "Demo 2: fast producer throttled by a slow consumer (cap=2)\n";
    constexpr int kN = 40;
    BoundedBuffer<int> buf(2);
    std::size_t max_seen = 0;

    std::thread producer([&] {
        for (int i = 0; i < kN; ++i) {
            buf.push(i);
            // Observe the queue length right after producing. Under backpressure
            // it can never exceed the capacity of 2.
            std::size_t s = buf.size();
            if (s > max_seen) max_seen = s;
        }
    });
    std::thread consumer([&] {
        volatile long long spin = 0;
        for (int i = 0; i < kN; ++i) {
            (void)buf.pop();
            // Simulate slow work WITHOUT sleeping (sleep must never be load-
            // bearing for correctness): just burn a bounded amount of arithmetic.
            for (int k = 0; k < 300000; ++k) spin = spin + k;
        }
    });

    producer.join();
    consumer.join();
    std::cout << "  max queue length observed=" << max_seen
              << " (capacity=2) -> " << (max_seen <= 2 ? "OK, backpressure held\n"
                                                       : "OVERFLOWED\n");
}

// --- Demo 3: the busy-wait bug vs the cv fix, side by side --------------------
// We do NOT run the busy-wait version (it would peg a core); we contrast the two
// pop() strategies so the reader can name the Alphagrep bug precisely.
void demo_busywait_vs_cv() {
    std::cout << "Demo 3: why the condition variable, not a spin loop\n";
    std::cout <<
        "  BUG (busy-wait):   pop(){ for(;;){ lock l(m); if(!q.empty()) break;\n"
        "                     } ... }  -> consumer wakes, sees empty, loops again\n"
        "                     immediately: 100% CPU, ~0 throughput, and it starves\n"
        "                     the producer that needs the core to make an item.\n"
        "  FIX (cv):          not_empty_.wait(lock, [&]{return !q_.empty();});\n"
        "                     -> the consumer atomically releases the lock and\n"
        "                     SLEEPS (0% CPU) until a producer's notify_one()\n"
        "                     wakes it to re-test the predicate. That is Demo 1.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 8: The Producer-Consumer Problem (Bounded Buffer)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_no_lost_items();
    std::cout << '\n';
    curriculum::demo_backpressure();
    std::cout << '\n';
    curriculum::demo_busywait_vs_cv();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A bounded buffer = fixed-capacity queue + 1 mutex + 2 condition\n"
        "     variables. It bounds memory and creates backpressure.\n"
        "  2. Two predicates: not_full = (size < capacity) for producers,\n"
        "     not_empty = (size > 0) for consumers. Each cv guards one predicate.\n"
        "  3. ALWAYS wait in a while-loop on the predicate. wait(lock, pred) does\n"
        "     this for you -- it re-checks pred under the lock on every wakeup,\n"
        "     defeating spurious wakeups AND stolen wakeups.\n"
        "  4. A cv is a wakeup bell, not state. The state (queue size) lives in\n"
        "     mutex-protected variables; the cv only wakes threads to re-test it.\n"
        "  5. push() notifies not_empty_; pop() notifies not_full_. Notifying\n"
        "     after unlocking avoids the woken thread bouncing off a held mutex.\n"
        "  6. Blocking on a cv sleeps at 0% CPU. A spin loop that re-checks an\n"
        "     empty queue burns a core and starves the producer -- the classic\n"
        "     busy-wait bug.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable — the wait-with-predicate
//   pattern at the heart of every producer/consumer buffer
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Rainer Grimm (Modernes C++): "Condition Variables" — a worked
//   producer/consumer using wait and notify
//   https://www.modernescpp.com/index.php/condition-variables/
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 —
//   building a thread-safe queue with condition variables
// =============================================================================
