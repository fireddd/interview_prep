#include <condition_variable>
#include <cstddef>
#include <deque>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Day 21: Thread-Safe Async Logger
================================

Logging looks trivial until many threads do it at once. If every thread that
wants to log grabs a mutex and then formats + writes the line to a file or to
stdout *while holding that mutex*, the mutex is held for the entire slow I/O.
Under load the threads spend most of their time queued behind each other on the
logger instead of doing real work. In a latency-sensitive system (say an HFT
order path) that is unacceptable: the thread that just made a trading decision
must not stall for microseconds because it wanted to write "order sent".

The fix is an *asynchronous* logger built on the producer/consumer pattern. A
"producer" is any thread that wants to log; a "consumer" is a single dedicated
background thread that owns the actual writing. When a producer calls `log(msg)`
it does the smallest possible amount of work under the lock -- push one string
onto a shared queue and wake the consumer -- then returns immediately. The slow
part (formatting, ordering, writing to the sink) happens later, on the
background thread, off the producer's hot path. The producer's *critical
section* (the code executed while the lock is held) is just "push + notify".

The shared queue is protected by a `std::mutex` (mutual-exclusion lock: only one
thread holds it at a time) plus a `std::condition_variable` (a way for the
consumer to sleep until there is work, instead of busy-spinning). That is the
same toolkit as a blocking queue; the twist this lesson drills is SHUTDOWN.

Shutdown is where async loggers lose data, and it is the thing interviewers
probe. When the program ends you must, in this exact order: (1) publish "no more
producers will call log()"; (2) let the background thread DRAIN every message
still sitting in the queue; (3) only THEN join it. If you flip (2) and (3) --
signal stop and immediately join, letting the consumer bail the moment it sees
the stop flag -- the tail of the queue is silently dropped and your last log
lines vanish. This lesson shows that bug, then the fix, and asserts that after a
clean shutdown EXACTLY N*M lines survived with per-producer order intact.

What you will be able to do after this lesson:
    - Build an async logger whose log() has a tiny, I/O-free critical section.
    - Implement flush-then-join shutdown that never drops the queue's tail.
    - Prove no lines are lost and each producer's lines stay in emission order.
    - Cut lock-hold time with a swap-batch drain (steal the queue, write unlocked).

Interview checkpoints:
    - "How do you keep log() off the slow I/O path?" (enqueue under the lock;
      format and write on the background thread).
    - "You stop the logger and lines go missing -- why?" (joined before draining;
      the consumer must empty the queue after the stop signal, before join).
    - "How would you reduce time spent holding the queue mutex?" (swap the whole
      queue into a local under the lock, unlock, then write -- no reordering).
*/


namespace curriculum {

// A single-consumer async logger. Invariants:
//   * queue_ + stopping_ are guarded by mu_ (the producer/consumer boundary).
//   * The background worker_ is the ONLY thread that writes to sink_.
//   * sink_mu_ guards sink_ so it can be inspected safely; there is no lock
//     nesting (mu_ and sink_mu_ are never held at the same time), so no deadlock.
class AsyncLogger {
public:
    AsyncLogger() : worker_([this] { run(); }) {}

    // Non-copyable: it owns a thread and OS-level state.
    AsyncLogger(const AsyncLogger&) = delete;
    AsyncLogger& operator=(const AsyncLogger&) = delete;

    ~AsyncLogger() { shutdown(); }  // safety net; shutdown() is idempotent.

    // Producer-facing. The whole critical section is "push one string + notify".
    // No formatting, no I/O -- that all happens later on the worker thread.
    void log(std::string msg) {
        {
            std::lock_guard<std::mutex> lk(mu_);
            queue_.push_back(std::move(msg));
        }
        cv_.notify_one();  // wake the consumer; done outside the lock on purpose.
    }

    // Flush-then-join shutdown, in the order that avoids dropping the tail:
    //   1. publish stopping_ = true under the lock;
    //   2. wake the worker;
    //   3. join -- but the worker only exits AFTER run() has drained the queue,
    //      so every already-enqueued line is written before this returns.
    void shutdown() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            if (stopping_) return;  // idempotent: safe to call twice.
            stopping_ = true;
        }
        cv_.notify_all();
        if (worker_.joinable()) worker_.join();
    }

    // A stable snapshot of everything written so far. Meaningful after shutdown()
    // (the join gives a happens-before edge); the mutex makes a mid-run peek safe.
    std::vector<std::string> sink_copy() {
        std::lock_guard<std::mutex> lk(sink_mu_);
        return sink_;
    }

    // How many times the worker acquired mu_ to drain. With swap-batching this is
    // <= the number of lines, because one lock acquisition can steal many lines.
    std::size_t lock_acquisitions() const { return lock_acquisitions_; }

private:
    void run() {
        std::vector<std::string> batch;
        for (;;) {
            {
                std::unique_lock<std::mutex> lk(mu_);
                // Sleep until there is work OR we have been told to stop. The
                // predicate also absorbs spurious wakeups.
                cv_.wait(lk, [this] { return stopping_ || !queue_.empty(); });

                // SWAP-BATCH DRAIN: steal the entire queue in O(1) and release
                // the lock immediately, so producers keep enqueuing while we
                // write. Order is preserved: batch holds the lines FIFO.
                batch.swap(queue_);
                ++lock_acquisitions_;  // worker-only field; no atomic needed.

                // Drain-before-exit: only leave once stopping_ AND nothing is
                // left. This is what makes shutdown lose zero lines.
                if (stopping_ && batch.empty()) return;
            }  // <-- mu_ released here, BEFORE the slow writes below.

            for (std::string& line : batch) write_line(line);
            batch.clear();
        }
    }

    void write_line(const std::string& line) {
        std::lock_guard<std::mutex> lk(sink_mu_);
        sink_.push_back(line);  // stand-in for the real slow I/O (file/socket).
    }

    std::mutex mu_;                   // guards queue_ and stopping_.
    std::condition_variable cv_;
    std::vector<std::string> queue_;  // pending lines, FIFO (push_back / drain).
    bool stopping_ = false;

    std::mutex sink_mu_;              // guards sink_.
    std::vector<std::string> sink_;   // where the worker writes, in order.

    std::size_t lock_acquisitions_ = 0;  // touched only by worker_.
    std::thread worker_;                  // MUST be declared last: run() uses
                                          // every field above, so they must be
                                          // fully constructed before it starts.
};

// --- Demo 1: log() is off the I/O path, and order is preserved ----------------
// One producer logs a few lines; after a clean shutdown we print the sink. The
// point: the producer never touched the sink -- the background thread did all
// the writing -- yet the lines come out in exactly the order they were logged.
void demo_producer_off_io_path() {
    std::cout << "Demo 1: producer only enqueues; the worker writes, in order\n";
    AsyncLogger logger;
    logger.log("boot: parsing config");
    logger.log("boot: opening sockets");
    logger.log("ready: accepting orders");
    logger.shutdown();  // flush + join: everything above is now written.

    for (const std::string& line : logger.sink_copy())
        std::cout << "  sink | " << line << '\n';
}

// --- Demo 2: the shutdown-ordering bug, shown then fixed -----------------------
// We fill a queue and raise the stop flag BEFORE starting the worker, so the
// interleaving is fixed and the outcome is fully deterministic (no sleeps, no
// luck). With drain_on_shutdown=false the worker bails the instant it sees the
// stop flag and writes 0 of n lines. With drain_on_shutdown=true it empties the
// queue first and writes all n. Same threads, one line of logic apart.
static std::size_t run_shutdown_scenario(int n, bool drain_on_shutdown) {
    std::mutex mu;
    std::condition_variable cv;
    std::deque<std::string> q;
    bool stopping = false;
    std::vector<std::string> sink;

    for (int i = 0; i < n; ++i) q.push_back("line-" + std::to_string(i));
    stopping = true;  // "no more producers" is already true before we start.

    std::thread worker([&] {
        for (;;) {
            std::unique_lock<std::mutex> lk(mu);
            cv.wait(lk, [&] { return stopping || !q.empty(); });

            if (!drain_on_shutdown && stopping) {
                return;  // BUG: leaves everything still queued unwritten.
            }
            if (q.empty()) return;  // correct exit: stopping AND fully drained.

            std::string line = std::move(q.front());
            q.pop_front();
            lk.unlock();
            sink.push_back(line);
        }
    });
    cv.notify_all();
    worker.join();
    return sink.size();
}

void demo_shutdown_ordering() {
    std::cout << "Demo 2: join-before-drain drops the tail; drain-then-join saves it\n";
    const int n = 100;
    std::size_t dropped = run_shutdown_scenario(n, /*drain_on_shutdown=*/false);
    std::size_t drained = run_shutdown_scenario(n, /*drain_on_shutdown=*/true);
    std::cout << "  stop-then-bail  : wrote " << dropped << "/" << n
              << " (the other " << (n - static_cast<int>(dropped))
              << " were silently lost)\n";
    std::cout << "  drain-then-join : wrote " << drained << "/" << n
              << " -> " << (drained == static_cast<std::size_t>(n)
                                ? "OK, nothing lost\n" : "MISMATCH\n");
}

// --- Demo 3: N producers x M messages, nothing dropped, per-producer order ----
// The real stress test interviewers ask for. Each producer emits M messages
// tagged "P<t>#<i>". After a clean shutdown the sink must hold EXACTLY N*M lines
// and, for each producer, its lines must appear in emission order 0,1,2,...,M-1
// (interleaving ACROSS producers is arbitrary and fine).
void demo_no_dropped_lines() {
    std::cout << "Demo 3: 8 producers x 1000 messages, clean shutdown, verify\n";
    constexpr int kProducers = 8;
    constexpr int kPer = 1000;

    AsyncLogger logger;
    std::vector<std::thread> producers;
    for (int t = 0; t < kProducers; ++t) {
        producers.emplace_back([&logger, t] {
            for (int i = 0; i < kPer; ++i)
                logger.log("P" + std::to_string(t) + "#" + std::to_string(i));
        });
    }
    for (std::thread& th : producers) th.join();
    logger.shutdown();  // drains whatever is left, then joins the worker.

    std::vector<std::string> sink = logger.sink_copy();
    std::vector<int> next(kProducers, 0);  // expected next seq per producer.
    bool order_ok = true;
    for (const std::string& line : sink) {
        std::size_t hash = line.find('#');
        int producer = std::stoi(line.substr(1, hash - 1));
        int seq = std::stoi(line.substr(hash + 1));
        if (seq != next[producer]) order_ok = false;  // gap or reordering.
        ++next[producer];
    }
    const std::size_t expected = static_cast<std::size_t>(kProducers) * kPer;
    std::cout << "  lines written = " << sink.size() << " (expected " << expected
              << ") -> " << (sink.size() == expected ? "none dropped" : "DROPPED")
              << "; per-producer order " << (order_ok ? "preserved\n" : "BROKEN\n");
}

// --- Demo 4: the swap-batch drain amortizes lock cost -------------------------
// A naive consumer locks, pops ONE line, unlocks, writes -- one lock acquisition
// per line. Our consumer locks, swaps out the WHOLE queue, unlocks, then writes
// the batch -- so a single lock acquisition can carry many lines. We report the
// ratio; lock_acquisitions() is always <= the number of lines, and under load it
// is much less, which is exactly the reduced lock-hold time we want.
void demo_batch_drain_reduces_lock_time() {
    std::cout << "Demo 4: swap-batch drain -> fewer lock acquisitions per line\n";
    constexpr int kProducers = 8;
    constexpr int kPer = 2000;

    AsyncLogger logger;
    std::vector<std::thread> producers;
    for (int t = 0; t < kProducers; ++t) {
        producers.emplace_back([&logger] {
            for (int i = 0; i < kPer; ++i) logger.log("msg-" + std::to_string(i));
        });
    }
    for (std::thread& th : producers) th.join();
    logger.shutdown();

    const std::size_t lines = logger.sink_copy().size();
    const std::size_t locks = logger.lock_acquisitions();
    std::cout << "  drained " << lines << " lines in " << locks
              << " worker lock acquisitions (per-line locking would need "
              << lines << ")\n";
    std::cout << "  Other ways to shrink the critical section: hand off to a\n"
                 "  single writer thread (done here), or a lock-free MPSC queue\n"
                 "  -- none may reorder a producer's lines.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 21: Thread-Safe Async Logger\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_producer_off_io_path();
    std::cout << '\n';
    curriculum::demo_shutdown_ordering();
    std::cout << '\n';
    curriculum::demo_no_dropped_lines();
    std::cout << '\n';
    curriculum::demo_batch_drain_reduces_lock_time();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Async logging = producer/consumer: log() enqueues under the lock\n"
        "     and returns; a single background thread does the slow writing.\n"
        "  2. Keep log()'s critical section tiny -- push + notify, no I/O -- so\n"
        "     producers never stall behind each other on the logger.\n"
        "  3. Clean shutdown order: signal stop -> DRAIN the queue -> join. Join\n"
        "     before draining and the tail of the queue is silently lost.\n"
        "  4. The drain loop exits only when stopping AND the queue is empty; that\n"
        "     single condition is what guarantees zero dropped lines.\n"
        "  5. Swap the whole queue out under the lock, then write unlocked: fewer\n"
        "     lock acquisitions, shorter hold time, and order still preserved.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::condition_variable -- the producer/consumer handoff from
//   logging threads to the single background I/O thread (notify + wait)
//   https://en.cppreference.com/w/cpp/thread/condition_variable
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 -- building a
//   thread-safe queue with condition variables (the async logger's backbone).
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.8 -- designing
//   concurrent code: minimizing lock hold time (swap the batch out, write it
//   unlocked) so slow I/O never serializes the producers.
// =============================================================================
