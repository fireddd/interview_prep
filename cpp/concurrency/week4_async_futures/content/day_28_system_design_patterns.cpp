#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <deque>
#include <iostream>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <vector>

/*
Day 28: Async Structural Patterns (Pipeline, Fan-out/Fan-in, Backpressure)
==========================================================================

Once you can spawn threads and lock a mutex, the next question is *how do I wire
threads together into a system?* Real servers, trading engines, and data
processors are not one blob of threads all touching one lock -- they are threads
connected by QUEUES, arranged into a small number of reusable shapes. This
lesson builds three of those shapes for real, with real threads, and a queue you
could actually ship.

The single most important building block is a *bounded blocking queue*. "Queue"
you know from LeetCode. "Blocking" means: a thread that pops from an empty queue
does not spin or return an error -- it goes to sleep and is woken when an item
arrives. "Bounded" means the queue has a maximum capacity: a thread that pushes
into a full queue goes to sleep until a slot frees up. That second sleep is the
whole game. It is called BACKPRESSURE: a slow consumer literally reaches back
through the queue and forces a fast producer to slow down, because the producer
cannot push item N+1 until the consumer has taken item N. Without a bound, a
producer that is faster than its consumer will pile unbounded work into memory --
latency climbs, RAM blows up, and eventually the process is killed. In an HFT
feed handler an unbounded internal queue is how you turn a microsecond of jitter
into a multi-gigabyte memory spike and a blown risk limit; the bound is a safety
valve that trades throughput for a hard cap on in-flight work.

We express "no more items are coming" with a CLOSE operation (the clean version
of a "poison pill" sentinel). Closing wakes every blocked thread; a consumer
that finds the queue closed and drained gets an empty result and exits its loop.
This is how you shut a pipeline down without leaking threads: close the first
queue, each stage drains and closes the next, and every thread joins cleanly.

The three shapes we build on top of that queue:
  - PIPELINE: stage1 -> stage2 -> stage3, each a thread, connected by queues.
    Like an assembly line; each item is transformed a bit at each stage.
  - FAN-OUT / FAN-IN: one source hands work to N identical workers (fan-out),
    whose results are collected back into one aggregate (fan-in). This is how
    you parallelize an embarrassingly-parallel map step.
  - BACKPRESSURE: a deliberately tiny bounded queue in front of a slow consumer,
    proving the number of in-flight items never exceeds the capacity even when
    the producer is far faster.

What you will be able to do after this lesson:
    - Implement a bounded blocking queue with two condition variables and close().
    - Wire threads into a pipeline and shut it down without leaking or hanging.
    - Parallelize a stage with fan-out/fan-in and aggregate the results.
    - Explain backpressure and prove a bound caps in-flight work and memory.

Interview checkpoints:
    - "Why does a bounded queue need TWO condition variables, not one?"
    - "How do you cleanly shut down a multi-stage pipeline?" (close cascades)
    - "A fast producer overwhelms a slow consumer -- what fixes it?" (backpressure)
    - "Where does the bound help in a low-latency system?" (memory + tail latency)
*/

namespace curriculum {

// A tiny mutex-guarded print helper. std::cout is a shared resource: two threads
// writing to it concurrently is a data race on the stream's internal state and
// produces interleaved garbage. (std::osyncstream from <syncstream> would do
// this for us, but it is missing on some libc++ builds, so we roll our own.)
std::mutex g_cout_mu;
void say(const std::string& line) {
    std::lock_guard<std::mutex> lk(g_cout_mu);
    std::cout << line;
}

// --- The reusable building block: a bounded blocking queue --------------------
//
// Invariant: q_.size() is always <= capacity_. Protected by mu_.
// Two condition variables because there are TWO reasons a thread waits:
//   not_full_  : a pusher waits here while the queue is full.
//   not_empty_ : a popper waits here while the queue is empty.
// One CV would work but would wake pushers to recheck "empty" and poppers to
// recheck "full" -- spurious wakeups and wasted cycles. Two CVs wake exactly the
// side that can now make progress.
template <class T>
class BoundedQueue {
public:
    explicit BoundedQueue(std::size_t capacity) : capacity_(capacity) {}

    // Push an item, blocking while the queue is full. Returns false if the queue
    // was closed before the item could be enqueued (so producers know to stop).
    bool push(T item) {
        std::unique_lock<std::mutex> lk(mu_);
        // Wait until there is room OR the queue is closed. The predicate form of
        // wait() re-checks under the lock and is immune to spurious wakeups.
        not_full_.wait(lk, [this] { return q_.size() < capacity_ || closed_; });
        if (closed_) return false;
        q_.push_back(std::move(item));
        if (q_.size() > max_observed_) max_observed_ = q_.size();
        lk.unlock();               // unlock before notify: the woken thread does
        not_empty_.notify_one();   // not immediately block on a lock we still hold.
        return true;
    }

    // Pop an item, blocking while the queue is empty. Returns nullopt only when
    // the queue is closed AND fully drained -- the signal to a consumer to exit.
    std::optional<T> pop() {
        std::unique_lock<std::mutex> lk(mu_);
        not_empty_.wait(lk, [this] { return !q_.empty() || closed_; });
        if (q_.empty()) return std::nullopt;  // closed and drained
        T item = std::move(q_.front());
        q_.pop_front();
        lk.unlock();
        not_full_.notify_one();
        return item;
    }

    // Announce that no more items will ever be pushed. Wakes EVERY blocked thread
    // (notify_all) so pushers stop and poppers can observe drained-and-closed.
    void close() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            closed_ = true;
        }
        not_empty_.notify_all();
        not_full_.notify_all();
    }

    // High-water mark: the largest size the queue ever reached. Used to prove the
    // bound held. Safe to read only after all producing/consuming threads joined.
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

// --- Demo 1: PIPELINE ---------------------------------------------------------
// stage1 emits 1..N -> stage2 squares -> stage3 sums. Each stage is its own
// thread. Shutdown cascades: stage1 closes q1, stage2 drains q1 then closes q2,
// stage3 drains q2 then reports. No sentinels, no sleeps-for-correctness.
void demo_pipeline() {
    say("Demo 1: PIPELINE  stage1(emit) -> stage2(square) -> stage3(sum)\n");
    constexpr long long N = 1000;

    BoundedQueue<long long> q1(16);   // stage1 -> stage2
    BoundedQueue<long long> q2(16);   // stage2 -> stage3
    long long pipeline_sum = 0;

    std::thread stage1([&] {
        for (long long i = 1; i <= N; ++i) q1.push(i);
        q1.close();                    // no more raw items
    });
    std::thread stage2([&] {
        while (auto v = q1.pop()) q2.push(*v * *v);  // transform each item
        q2.close();                    // upstream drained -> no more squares
    });
    std::thread stage3([&] {
        while (auto v = q2.pop()) pipeline_sum += *v;
    });

    stage1.join();
    stage2.join();
    stage3.join();

    // sum of i^2 for i=1..N = N(N+1)(2N+1)/6
    const long long expected = N * (N + 1) * (2 * N + 1) / 6;
    say("  pipeline_sum=" + std::to_string(pipeline_sum) +
        " expected=" + std::to_string(expected) + " -> " +
        (pipeline_sum == expected ? "OK, every item flowed through once\n"
                                  : "MISMATCH\n"));
}

// --- Demo 2: FAN-OUT / FAN-IN -------------------------------------------------
// One source feeds a work queue; N workers pop, transform, and push into a
// results queue (fan-out). A coordinator joins the workers and closes the
// results queue; the main thread aggregates every result (fan-in).
void demo_fan_out_fan_in() {
    say("Demo 2: FAN-OUT/FAN-IN  1 source -> 4 workers -> 1 aggregator\n");
    constexpr long long N = 1000;
    constexpr int kWorkers = 4;

    BoundedQueue<long long> work(32);
    BoundedQueue<long long> results(32);

    std::thread source([&] {
        for (long long i = 1; i <= N; ++i) work.push(i);
        work.close();
    });

    std::vector<std::thread> workers;
    for (int w = 0; w < kWorkers; ++w) {
        workers.emplace_back([&] {
            // Each worker keeps pulling until the work queue is closed & drained.
            while (auto v = work.pop()) results.push(*v * 2);  // the "map" step
        });
    }

    // Coordinator: once every worker has exited, no more results can appear, so
    // it is safe to close the results queue and let the aggregator finish.
    std::thread closer([&] {
        for (auto& t : workers) t.join();
        results.close();
    });

    long long total = 0;
    long long count = 0;
    while (auto v = results.pop()) { total += *v; ++count; }

    source.join();
    closer.join();

    const long long expected = N * (N + 1);  // sum of 2*i for i=1..N
    say("  received " + std::to_string(count) + " results (expected " +
        std::to_string(N) + "), total=" + std::to_string(total) +
        " expected=" + std::to_string(expected) + " -> " +
        (count == N && total == expected ? "OK, none lost or duplicated\n"
                                         : "MISMATCH\n"));
}

// --- Demo 3: BACKPRESSURE -----------------------------------------------------
// A fast producer, a deliberately small queue, and a slow consumer. The bound
// forces the producer to block: no matter how eager it is, the number of
// in-flight (produced-but-not-yet-consumed) items never exceeds the capacity.
// We prove it with the queue's high-water mark.
void demo_backpressure() {
    say("Demo 3: BACKPRESSURE  fast producer, capacity=2, slow consumer\n");
    constexpr std::size_t kCap = 2;
    constexpr int kItems = 50;

    BoundedQueue<int> q(kCap);

    std::thread producer([&] {
        // No throttling here at all: the producer pushes as fast as it can. The
        // ONLY thing slowing it down is push() blocking on the full queue.
        for (int i = 0; i < kItems; ++i) q.push(i);
        q.close();
    });

    int consumed = 0;
    std::thread consumer([&] {
        while (auto v = q.pop()) {
            ++consumed;
            (void)*v;
            // Simulate slow work. This sleep illustrates a slow consumer only;
            // the correctness claim (high-water <= capacity) holds for ANY timing
            // because the bound is enforced structurally, not by the sleep.
            std::this_thread::sleep_for(std::chrono::microseconds(200));
        }
    });

    producer.join();
    consumer.join();

    const std::size_t hw = q.max_observed();
    say("  consumed=" + std::to_string(consumed) + "/" + std::to_string(kItems) +
        ", high-water mark=" + std::to_string(hw) + " (capacity=" +
        std::to_string(kCap) + ") -> " +
        (consumed == kItems && hw <= kCap
             ? "OK, in-flight work never exceeded the bound\n"
             : "MISMATCH\n"));
}

}  // namespace curriculum

int main() {
    std::cout << "Day 28: Async Structural Patterns\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_pipeline();
    std::cout << '\n';
    curriculum::demo_fan_out_fan_in();
    std::cout << '\n';
    curriculum::demo_backpressure();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A bounded blocking queue (mutex + not_full + not_empty + closed) is\n"
        "     the universal connector between threads. Push blocks when full, pop\n"
        "     blocks when empty, close() cascades a clean shutdown.\n"
        "  2. Two condition variables wake exactly the side that can progress:\n"
        "     a pusher when a slot frees, a popper when an item arrives.\n"
        "  3. PIPELINE: stages as threads joined by queues; shutdown cascades\n"
        "     close from the first stage to the last -- no threads left hanging.\n"
        "  4. FAN-OUT/FAN-IN: one source -> N workers -> one aggregator; a\n"
        "     coordinator joins workers before closing the results queue.\n"
        "  5. BACKPRESSURE: the bound makes a slow consumer throttle a fast\n"
        "     producer, capping in-flight items (proven by the high-water mark)\n"
        "     and therefore capping memory and tail latency.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable -- the wait/notify behind a BOUNDED
//   queue, the mechanism that turns a full buffer into backpressure
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.8 -- designing
//   concurrent code: pipelines, dividing work, and data-flow between threads.
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.9 -- thread
//   pools that back the fan-out/fan-in stages built in this lesson.
// =============================================================================
