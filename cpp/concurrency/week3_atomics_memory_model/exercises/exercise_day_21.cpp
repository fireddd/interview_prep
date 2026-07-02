#include <cassert>
#include <condition_variable>
#include <cstddef>
#include <cstdio>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Exercise - Day 21: Thread-Safe Async Logger
===========================================

Problem:
    Finish the AsyncLogger below. Producers call log(msg); a single background
    thread drains the queue and writes each line to sink_ IN ORDER. Shutdown
    must flush every already-enqueued line before the worker is joined.

    Implement the three TODO stubs:
        1. log()      -- tiny critical section: push msg, notify. No I/O here.
        2. run()      -- the background drain loop; exit only when told to stop
                         AND the queue is empty (so nothing is dropped).
        3. shutdown() -- signal stop, then join AFTER the queue has drained.

    tests() spawns N producers x M messages and asserts that after shutdown the
    sink holds EXACTLY N*M lines with each producer's lines in emission order.
    It FAILS until all three stubs are correct. The reference is in
    ../solutions/solution_day_21.cpp -- open it only after you have tried.

Quiz:
Q1: How do you keep log() off the slow I/O path?
A1: The producer only enqueues under the lock (push one string) and notifies the
    consumer, then returns. Formatting and the actual write happen later on the
    background thread, so the producer's critical section holds the mutex for a
    constant, tiny amount of time -- never for I/O.

Q2: You call shutdown and the last few log lines are missing. What ordering bug
    causes it, and what is the fix?
A2: The worker was joined (or bailed out) as soon as it saw the stop flag,
    before emptying the queue, so the tail was dropped. Fix: on stop the worker
    must keep draining until the queue is empty and only THEN exit; shutdown
    signals stop, wakes the worker, and joins after that drain completes. The
    drain loop's exit condition is "stopping AND queue empty", never just
    "stopping".

Q3: How do you reduce the time the worker holds the queue mutex?
A3: Batch: under the lock, swap the whole queue into a local container in O(1),
    release the lock, then write the batch outside the lock. One lock
    acquisition carries many lines instead of one-lock-per-line, and order is
    preserved because the swapped-out container is still FIFO.
*/


namespace curriculum {

class AsyncLogger {
public:
    AsyncLogger() : worker_([this] { run(); }) {}

    AsyncLogger(const AsyncLogger&) = delete;
    AsyncLogger& operator=(const AsyncLogger&) = delete;

    ~AsyncLogger() { shutdown(); }  // safety net; shutdown() must be idempotent.

    // TODO(you): tiny critical section only. Under mu_, push msg onto queue_,
    // then (outside the lock is fine) notify the worker via cv_. Do NOT format
    // or write to the sink here -- that is the worker's job.
    void log(std::string msg) {
        (void)msg;  // remove once implemented
    }

    // TODO(you): flush-then-join shutdown, idempotent.
    //   1. Under mu_, if already stopping_ return; else set stopping_ = true.
    //   2. notify the worker (notify_all).
    //   3. join worker_ -- by the time run() returns it must have drained the
    //      queue, so every enqueued line is written before this returns.
    // The placeholder below just joins; it neither signals stop nor guarantees a
    // flush, so with a real run() it would hang. Replace it.
    void shutdown() {
        if (worker_.joinable()) worker_.join();
    }

    std::vector<std::string> sink_copy() {
        std::lock_guard<std::mutex> lk(sink_mu_);
        return sink_;
    }

private:
    // TODO(you): the drain loop.
    //   Loop forever:
    //     - lock mu_ with a unique_lock;
    //     - cv_.wait until (stopping_ || queue_ not empty);
    //     - move the queued lines out of queue_ (swapping the whole vector into a
    //       local is the efficient way and keeps FIFO order);
    //     - if stopping_ AND there is nothing left to write, RETURN;
    //     - release the lock, then write each drained line with write_line().
    // The placeholder returns immediately, so the sink stays empty and tests()
    // fails until you implement this.
    void run() {
    }

    void write_line(const std::string& line) {
        std::lock_guard<std::mutex> lk(sink_mu_);
        sink_.push_back(line);  // stand-in for slow I/O; worker is the sole writer.
    }

    std::mutex mu_;                   // guards queue_ and stopping_.
    std::condition_variable cv_;
    std::vector<std::string> queue_;  // pending lines, FIFO.
    [[maybe_unused]] bool stopping_ = false;  // you will use this in run()/shutdown().

    std::mutex sink_mu_;              // guards sink_.
    std::vector<std::string> sink_;   // where the worker writes, in order.

    std::thread worker_;              // declared last: run() uses the fields above.
};

}  // namespace curriculum


// N producers x M messages: after a clean shutdown the sink must contain exactly
// N*M lines and each producer's lines must appear in the order it emitted them.
static void tests() {
    constexpr int kProducers = 8;
    constexpr int kPer = 500;

    curriculum::AsyncLogger logger;
    std::vector<std::thread> producers;
    for (int t = 0; t < kProducers; ++t) {
        producers.emplace_back([&logger, t] {
            for (int i = 0; i < kPer; ++i)
                logger.log("P" + std::to_string(t) + "#" + std::to_string(i));
        });
    }
    for (std::thread& th : producers) th.join();
    logger.shutdown();

    std::vector<std::string> sink = logger.sink_copy();

    // (1) No dropped lines.
    assert(sink.size() == static_cast<std::size_t>(kProducers) * kPer);

    // (2) Per-producer emission order preserved.
    std::vector<int> next(kProducers, 0);
    for (const std::string& line : sink) {
        std::size_t hash = line.find('#');
        int producer = std::stoi(line.substr(1, hash - 1));
        int seq = std::stoi(line.substr(hash + 1));
        assert(seq == next[producer]);  // no gaps, no reordering.
        ++next[producer];
    }
    for (int t = 0; t < kProducers; ++t) assert(next[t] == kPer);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
