#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <iostream>
#include <latch>
#include <mutex>
#include <optional>
#include <queue>
#include <semaphore>
#include <string>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Week 1 Capstone: A Concurrent Download Manager
==============================================

This program integrates the whole week into one working system: a fixed pool of
worker threads that "download" a list of items concurrently, with a hard cap on
how many downloads may be in flight at once, live progress reporting, and a clean
one-shot completion signal. Nothing here is a toy demo function -- it is a small
but real bounded thread pool.

Primitives used, and why (state the invariant + the primitive -- Week 1's habit):

  - std::mutex + std::condition_variable  -> the TASK QUEUE (Day 3, Day 5).
      Invariant: the queue is FIFO and only touched under `mu_`. Workers block on
      `cv_` while it's empty instead of busy-waiting; a "closed" flag plus
      notify_all() wakes everyone for shutdown (a legitimate notify_all: the
      shutdown state concerns every waiter).

  - std::counting_semaphore  -> the IN-FLIGHT CONCURRENCY CAP (Day 6).
      Invariant: at most `max_in_flight` downloads run their network phase at
      once (like a bandwidth/connection budget), even though there may be more
      worker threads than that. A worker acquires a permit before the transfer
      and releases it after -- and, crucially, the permit models a resource that
      could be released by a different actor, exactly the semaphore semantics.

  - std::latch  -> COMPLETION (Day 6).
      Invariant: main() proceeds past `all_done.wait()` only after every one of
      the N items has been fully processed. One-shot: perfect for "join on work,
      not on threads".

  - std::atomic counters  -> PROGRESS without a lock on the hot path (Day 1).
      completed_/succeeded_/failed_/bytes_ are atomics so any thread can bump
      them cheaply; a separate reporter thread reads them to print progress.

  - std::jthread  -> workers and reporter auto-join on scope exit (Day 2), so
      there is no way to forget a join and std::terminate.

Shape: producer (main) enqueues Task{id,size}; K worker jthreads pop tasks,
gate on the semaphore, simulate a transfer, update atomics, count_down the
latch; a reporter jthread prints progress until the latch opens. Clean shutdown
closes the queue and notify_all()s.

Extension TODOs (clearly marked, core works without them) are listed at the end.
*/


namespace curriculum {

// One unit of work: a simulated download of `size_bytes` bytes for a URL id.
struct Task {
    int id;
    std::uint32_t size_bytes;
};

// A closable, thread-safe FIFO task queue (Day 5's bounded-queue idea, minus the
// upper bound: the producer finishes enqueuing before workers drain, and close()
// provides orderly shutdown). Invariants below are all protected by mu_.
class TaskQueue {
public:
    void push(Task t) {
        {
            std::lock_guard<std::mutex> lk(mu_);
            q_.push(t);
        }
        cv_.notify_one();     // one queued item -> wake one worker
    }

    // Blocks until an item is available or the queue is closed & drained.
    // Returns nullopt only when closed and empty (the worker's exit signal).
    std::optional<Task> pop() {
        std::unique_lock<std::mutex> lk(mu_);
        cv_.wait(lk, [this] { return closed_ || !q_.empty(); });
        if (q_.empty()) return std::nullopt;   // implies closed_
        Task t = q_.front();
        q_.pop();
        return t;
    }

    void close() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            closed_ = true;
        }
        cv_.notify_all();     // shutdown concerns EVERY waiter -> notify_all
    }

private:
    std::mutex mu_;
    std::condition_variable cv_;
    std::queue<Task> q_;
    bool closed_ = false;
};

// Deterministic pseudo-work: a tiny hash over the "bytes" so runtime scales with
// size without relying on sleep for correctness (only for a touch of realism).
inline std::uint64_t simulate_transfer(const Task& t) {
    std::uint64_t h = 1469598103934665603ULL;      // FNV-ish
    std::uint32_t chunks = (t.size_bytes / 1024) + 1;
    for (std::uint32_t i = 0; i < chunks; ++i) {
        h ^= (t.id * 2654435761u) + i;
        h *= 1099511628211ULL;
    }
    return h;
}

class DownloadManager {
public:
    DownloadManager(int num_workers, std::ptrdiff_t max_in_flight, int total_tasks)
        : in_flight_(max_in_flight),
          all_done_(total_tasks),
          total_tasks_(total_tasks),
          num_workers_(num_workers),
          cap_(static_cast<int>(max_in_flight)) {}

    // Enqueue every task, launch workers + a reporter, wait on the latch, and
    // shut down cleanly. Returns when all tasks are processed.
    void run(const std::vector<Task>& tasks) {
        std::cout << "Starting: " << total_tasks_ << " downloads, "
                  << num_workers_ << " workers, max "
                  << max_in_flight_str() << " in flight\n";

        // Producer: fill the queue up front, then close it. Workers exit when
        // they pop nullopt (closed & drained).
        for (const Task& t : tasks) queue_.push(t);
        queue_.close();

        std::vector<std::jthread> workers;
        for (int w = 0; w < num_workers_; ++w)
            workers.emplace_back([this, w] { worker_loop(w); });

        // Reporter prints progress until the latch opens. jthread's stop_token
        // lets us end it right after completion.
        std::jthread reporter([this](std::stop_token st) { report_loop(st); });

        all_done_.wait();          // <-- completion gate: all tasks processed
        reporter.request_stop();   // stop the reporter; jthreads auto-join here
    }                              // (workers already drained the closed queue)

    void print_summary() const {
        std::cout << "\nAll downloads finished.\n"
                  << "  completed = " << completed_.load() << " / " << total_tasks_ << "\n"
                  << "  succeeded = " << succeeded_.load() << "\n"
                  << "  failed    = " << failed_.load() << "\n"
                  << "  bytes     = " << bytes_.load() << "\n"
                  << "  checksum  = " << (checksum_.load() & 0xffff) << "\n";
    }

private:
    std::string max_in_flight_str() const {
        // in_flight_ has no query API; report the configured cap we stored.
        return std::to_string(cap_);
    }

    void worker_loop(int worker_id) {
        (void)worker_id;
        while (true) {
            std::optional<Task> task = queue_.pop();
            if (!task) break;                     // closed & drained -> done

            // Concurrency cap: acquire a permit before the "network" phase, so
            // at most `cap_` transfers run at once regardless of worker count.
            in_flight_.acquire();
            std::uint64_t result = simulate_transfer(*task);
            std::this_thread::sleep_for(1ms);     // pretend I/O latency
            in_flight_.release();

            // A deterministic "failure" rule so the demo exercises both paths:
            // every 7th id fails (e.g. simulated 404). Update atomics lock-free.
            bool ok = (task->id % 7 != 0);
            checksum_.fetch_add(result, std::memory_order_relaxed);
            if (ok) {
                succeeded_.fetch_add(1, std::memory_order_relaxed);
                bytes_.fetch_add(task->size_bytes, std::memory_order_relaxed);
            } else {
                failed_.fetch_add(1, std::memory_order_relaxed);
            }
            completed_.fetch_add(1, std::memory_order_relaxed);
            all_done_.count_down();               // one task fully processed
        }
    }

    void report_loop(std::stop_token st) {
        int last = -1;
        while (!st.stop_requested()) {
            int done = completed_.load(std::memory_order_relaxed);
            if (done != last) {
                int pct = total_tasks_ ? (done * 100 / total_tasks_) : 100;
                std::cout << "  progress: " << done << "/" << total_tasks_
                          << " (" << pct << "%)\n";
                last = done;
            }
            std::this_thread::sleep_for(2ms);
        }
    }

    TaskQueue queue_;
    std::counting_semaphore<64> in_flight_;   // template max >= any cap we use
    std::latch all_done_;
    std::atomic<int> completed_{0};
    std::atomic<int> succeeded_{0};
    std::atomic<int> failed_{0};
    std::atomic<std::uint64_t> bytes_{0};
    std::atomic<std::uint64_t> checksum_{0};
    int total_tasks_;
    int num_workers_;
    int cap_;                                  // mirror of max_in_flight for print
};

}  // namespace curriculum


int main() {
    std::cout << "Week 1 Capstone: Concurrent Download Manager\n";
    std::cout << std::string(72, '=') << "\n";

    constexpr int kTasks = 40;
    constexpr int kWorkers = 8;
    constexpr int kMaxInFlight = 4;   // fewer than workers -> the cap actually bites

    std::vector<curriculum::Task> tasks;
    tasks.reserve(kTasks);
    for (int i = 1; i <= kTasks; ++i)
        tasks.push_back({i, static_cast<std::uint32_t>(i * 1024)});  // varied sizes

    curriculum::DownloadManager mgr(kWorkers, kMaxInFlight, kTasks);
    mgr.run(tasks);
    mgr.print_summary();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A real worker pool = task queue (mutex+cv) + N worker threads that\n"
        "     block instead of busy-wait, with an orderly close()+notify_all.\n"
        "  2. A counting_semaphore caps concurrent in-flight work independently of\n"
        "     the number of worker threads (a bandwidth/connection budget).\n"
        "  3. A std::latch is the completion gate: main() waits on WORK finishing,\n"
        "     not on thread handles. jthreads then auto-join on scope exit.\n"
        "  4. Progress/counters are atomics: any thread bumps them lock-free while\n"
        "     a reporter reads them -- no lock on the hot path.\n"
        "  5. Every shared datum names its invariant and the primitive guarding it.\n";

    // ---- Extension TODOs (core above is complete and correct) ----------------
    // TODO(you): add per-task retry with capped attempts on simulated failure.
    // TODO(you): make the queue bounded so producers apply backpressure (Day 5).
    // TODO(you): return per-task results via std::future instead of atomics.
    // TODO(you): add cooperative cancellation of remaining tasks via stop_token.
    return 0;
}
