#include <chrono>
#include <condition_variable>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <future>
#include <iostream>
#include <latch>
#include <memory>
#include <mutex>
#include <queue>
#include <random>
#include <string>
#include <thread>
#include <type_traits>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std::chrono_literals;

/*
Capstone: A Simulated Distributed Task Processor
================================================

Distributed systems fail in ways single-machine code never does: a worker can be
slow, a message can be lost, and a request can be retried after it already
succeeded. This capstone builds a small task processor that survives all three
using the three tools the week has been building toward -- futures, timeouts,
and idempotency -- and prints a report proving it achieved an *exactly-once
effect* on top of *at-least-once delivery*.

The pieces. A submit API hands each task to a worker POOL and hands the caller a
std::future, which is a claim ticket for a result another thread will produce
later. Because a worker may be slow (a network hiccup) or fail transiently, a
per-task COORDINATOR wraps the future in a policy: it waits at most a fixed
TIMEOUT with future.wait_for, and on a timeout or a transient failure it RETRIES
the same task -- same task id -- up to K attempts. Retrying is what makes
delivery "at-least-once": a task may actually run more than once. A slow attempt
the coordinator gave up on is not cancelled; it keeps running in the background
and still applies its effect. So the SAME task can apply its result twice.

That is where IDEMPOTENCY saves us. Every task carries a unique id. The one place
an effect lands -- apply_result -- holds a set of already-completed ids under a
mutex; the first application for an id records it and mutates the shared ledger,
and every later application for that id is recognized as a duplicate and ignored.
The result: the ledger reflects each task's value exactly once, even though the
workers may have applied some of them twice. "At-least-once delivery + an
idempotent handler = exactly-once effect" is the load-bearing idea behind
payment processors, Kafka consumers, and RPC frameworks; here you can watch it
happen and read the counts.

Everything is reproducible. A single fixed-seed RNG decides, before any thread
starts, whether each (task id, attempt) will succeed fast, fail transiently, or
be slow-but-eventually-succeed. Timings use wide margins (slow attempts sleep far
longer than the timeout; fast ones return immediately) so the coordinator's
wait_for verdicts match the RNG's intent on any machine. The ledger sum and the
duplicate-suppression counts do not depend on thread interleaving at all.

Shared-state invariants (each datum, its rule, and its guard):
  - Ledger::ledger_, completed_, apply_attempts_, duplicates_suppressed_ : the
    running total, the set of applied ids, and the counters are all mutated only
    under Ledger::mu_. Invariant: an id contributes to ledger_ AT MOST once.
  - ThreadPool::tasks_ : pending closures, touched only under the pool mutex.
  - outcomes_ (the RNG-decided plan): built single-threaded before any worker
    starts, then only READ by workers -> safe without a lock (read-only shared).
  - Each TaskReport is written only by that task's own coordinator thread.

What you will be able to do after this lesson:
    - Apply a per-task timeout to a future with wait_for and retry on
      timeout/failure up to a bounded number of attempts.
    - Explain at-least-once vs exactly-once and why retries create duplicates.
    - Make an effect idempotent with a completed-id set so duplicates are safe.
    - Keep a randomized, multithreaded simulation fully reproducible.

Interview checkpoints:
    - "Your RPC client retries on timeout. The server had already applied the
      first call. How do you avoid double-charging?" (idempotency key + set)
    - "Where is the timeout enforced, and what happens to the slow attempt you
      abandoned?" (coordinator wait_for; it keeps running and its effect is
      deduplicated)
    - "How do you make a randomized concurrency test deterministic?"
*/


namespace curriculum {

// Mutex-guarded printer (libc++ here may lack std::osyncstream).
class SyncCout {
public:
    template <class... Ts>
    void line(Ts&&... parts) {
        std::scoped_lock lk(mu_);
        (std::cout << ... << parts);
        std::cout << '\n';
    }
private:
    std::mutex mu_;
};
SyncCout g_out;

// -------------------------------------------------------------------------
// ThreadPool: fixed workers, one shared queue, submit() returns a future.
// -------------------------------------------------------------------------
class ThreadPool {
public:
    explicit ThreadPool(unsigned n_workers) {
        for (unsigned i = 0; i < n_workers; ++i)
            workers_.emplace_back([this] { worker_loop(); });
    }

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    template <class F>
    auto submit(F job) -> std::future<std::invoke_result_t<F>> {
        using R = std::invoke_result_t<F>;
        auto task = std::make_shared<std::packaged_task<R()>>(std::move(job));
        std::future<R> fut = task->get_future();
        {
            std::scoped_lock lk(mu_);
            tasks_.emplace([task] { (*task)(); });
        }
        cv_.notify_one();
        return fut;
    }

    // Destructor waits for the queue to drain, so any abandoned slow attempt
    // has finished (and applied its effect) before we join and report.
    ~ThreadPool() {
        {
            std::scoped_lock lk(mu_);
            stop_ = true;
        }
        cv_.notify_all();
        for (auto& w : workers_) w.join();
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock lk(mu_);
                cv_.wait(lk, [this] { return stop_ || !tasks_.empty(); });
                if (stop_ && tasks_.empty()) return;
                job = std::move(tasks_.front());
                tasks_.pop();
            }
            job();
        }
    }

    std::vector<std::thread> workers_;
    std::queue<std::function<void()>> tasks_;
    std::mutex mu_;
    std::condition_variable cv_;
    bool stop_ = false;
};

// -------------------------------------------------------------------------
// Ledger: the single place an effect lands. Idempotent by construction.
// Invariant: each task id contributes to ledger_ at most once, no matter how
// many times apply() is called for it (at-least-once -> exactly-once).
// -------------------------------------------------------------------------
class Ledger {
public:
    // Returns true if this call actually applied the effect (first time for id),
    // false if it was recognized as a duplicate and suppressed.
    bool apply(int task_id, long value) {
        std::scoped_lock lk(mu_);
        ++apply_attempts_;
        if (!completed_.insert(task_id).second) {
            ++duplicates_suppressed_;
            return false;  // already applied once; ignore this duplicate
        }
        ledger_ += value;
        return true;
    }

    long total() const            { std::scoped_lock lk(mu_); return ledger_; }
    std::size_t applied_unique() const
                                  { std::scoped_lock lk(mu_); return completed_.size(); }
    std::size_t apply_attempts() const
                                  { std::scoped_lock lk(mu_); return apply_attempts_; }
    std::size_t duplicates_suppressed() const
                                  { std::scoped_lock lk(mu_); return duplicates_suppressed_; }
    bool has(int task_id) const   { std::scoped_lock lk(mu_); return completed_.count(task_id) > 0; }

private:
    mutable std::mutex mu_;
    long ledger_ = 0;
    std::unordered_set<int> completed_;
    std::size_t apply_attempts_ = 0;
    std::size_t duplicates_suppressed_ = 0;
};

// The RNG-decided fate of one attempt of one task.
enum class Outcome {
    kSuccessFast,   // returns immediately, applies its effect
    kFailTransient, // returns immediately with failure, applies nothing
    kSlowSuccess    // sleeps past the timeout, then applies (coordinator retries)
};

struct Task {
    int id;
    long value;  // the amount this task contributes to the ledger, exactly once
};

// Coordinator-visible record for the report. Written only by that task's
// coordinator thread.
struct TaskReport {
    int id = 0;
    long value = 0;
    int attempts = 0;
    bool confirmed = false;   // coordinator saw a fast success within timeout
    std::string history;      // e.g. "timeout, fail, ok"
};

// -------------------------------------------------------------------------
// Simulator: owns the outcome plan and the ledger; executes one attempt.
// The execution is what a "remote worker" does: consult the plan, maybe sleep,
// maybe fail, and on success apply the effect to the ledger.
// -------------------------------------------------------------------------
class Simulator {
public:
    Simulator(std::vector<Task> tasks, int max_attempts, unsigned seed,
              std::chrono::milliseconds slow_delay)
        : tasks_(std::move(tasks)),
          max_attempts_(max_attempts),
          slow_delay_(slow_delay) {
        build_plan(seed);
    }

    // Runs on a pool worker. Returns true on success (fast or slow), false on
    // transient failure. On any success it applies the effect exactly here,
    // which is the at-least-once delivery point.
    bool execute(int task_id, int attempt) {
        const Outcome o = outcomes_[static_cast<std::size_t>(task_id)]
                                   [static_cast<std::size_t>(attempt - 1)];
        if (o == Outcome::kFailTransient) return false;
        if (o == Outcome::kSlowSuccess) std::this_thread::sleep_for(slow_delay_);
        ledger_.apply(task_id, tasks_[static_cast<std::size_t>(task_id)].value);
        return true;  // both kSuccessFast and kSlowSuccess succeed
    }

    const std::vector<Task>& tasks() const { return tasks_; }
    int max_attempts() const { return max_attempts_; }
    Ledger& ledger() { return ledger_; }

    // Sum of values that will be applied at least once = tasks that have at
    // least one non-failing attempt among the attempts a coordinator can make.
    long expected_ledger() const {
        long sum = 0;
        for (const auto& t : tasks_) {
            const auto& plan = outcomes_[static_cast<std::size_t>(t.id)];
            for (Outcome o : plan) {
                if (o != Outcome::kFailTransient) { sum += t.value; break; }
            }
        }
        return sum;
    }

private:
    void build_plan(unsigned seed) {
        // A single fixed-seed RNG, consumed single-threaded, so the whole plan
        // is reproducible run to run.
        std::mt19937 rng(seed);
        std::uniform_real_distribution<double> unit(0.0, 1.0);
        outcomes_.resize(tasks_.size());
        for (std::size_t t = 0; t < tasks_.size(); ++t) {
            outcomes_[t].resize(static_cast<std::size_t>(max_attempts_));
            for (int a = 0; a < max_attempts_; ++a) {
                const double r = unit(rng);
                Outcome o;
                if (r < 0.30)      o = Outcome::kFailTransient;  // ~30% fail
                else if (r < 0.55) o = Outcome::kSlowSuccess;    // ~25% slow
                else               o = Outcome::kSuccessFast;    // ~45% fast ok
                outcomes_[t][static_cast<std::size_t>(a)] = o;
            }
        }
    }

    std::vector<Task> tasks_;
    int max_attempts_;
    std::chrono::milliseconds slow_delay_;
    std::vector<std::vector<Outcome>> outcomes_;  // read-only after build_plan
    Ledger ledger_;
};

// -------------------------------------------------------------------------
// Coordinator: the retry-with-timeout policy for ONE task. Runs on its own
// thread so many tasks are coordinated concurrently against the shared pool.
// -------------------------------------------------------------------------
TaskReport coordinate_task(Simulator& sim, ThreadPool& pool, const Task& task,
                           std::chrono::milliseconds timeout) {
    TaskReport report;
    report.id = task.id;
    report.value = task.value;

    for (int attempt = 1; attempt <= sim.max_attempts(); ++attempt) {
        ++report.attempts;
        // Submit this attempt to the worker pool; we get a future for it.
        std::future<bool> fut = pool.submit(
            [&sim, id = task.id, attempt] { return sim.execute(id, attempt); });

        // Enforce the timeout. A slow attempt will not be ready in time; we
        // abandon the wait (the attempt keeps running and will apply its
        // effect) and retry.
        if (fut.wait_for(timeout) == std::future_status::ready) {
            const bool ok = fut.get();
            if (!report.history.empty()) report.history += ", ";
            report.history += ok ? "ok" : "fail";
            if (ok) {                 // fast success: coordinator is satisfied
                report.confirmed = true;
                break;
            }
            // transient failure: loop and retry the same task id
        } else {
            if (!report.history.empty()) report.history += ", ";
            report.history += "timeout";
            // slow attempt abandoned; retry the same task id
        }
    }
    return report;
}

// Drive the whole simulation and print the report.
void run_processor_simulation() {
    // A batch of tasks, each with a distinct known value so we can verify the
    // ledger arithmetic. id == index keeps the plan lookup simple.
    std::vector<Task> tasks;
    for (int i = 0; i < 8; ++i) tasks.push_back(Task{i, (i + 1) * 10L});

    constexpr int kMaxAttempts = 4;
    constexpr unsigned kSeed = 20240607u;   // fixed -> reproducible plan
    constexpr auto kTimeout = 50ms;         // per-attempt coordinator timeout
    constexpr auto kSlowDelay = 200ms;      // slow attempts sleep well past it

    // sim (and its ledger) must outlive the pool, because pool workers call
    // sim.execute(). The pool lives in an inner scope: when it is destroyed its
    // destructor drains every in-flight attempt -- including a slow one a
    // coordinator abandoned -- so all effects have landed before we read the
    // ledger. No sleeping-for-a-deadline guesswork.
    Simulator sim(tasks, kMaxAttempts, kSeed, kSlowDelay);
    std::vector<TaskReport> results;

    {
        // Size the pool so no attempt ever waits in the queue behind abandoned
        // slow attempts: with tasks * max_attempts workers, every submitted
        // attempt starts immediately, so a fast attempt cannot be misjudged as
        // "timed out" merely because a worker was busy. That keeps the wait_for
        // verdicts (and therefore the whole run) deterministic.
        ThreadPool pool(static_cast<unsigned>(tasks.size()) * kMaxAttempts);

        g_out.line("Submitting ", tasks.size(), " tasks (max ", kMaxAttempts,
                   " attempts each, timeout=50ms, slow=200ms, seed=", kSeed, ")");

        // Launch one coordinator per task. A latch releases them together so the
        // retry storm overlaps, exercising the pool under concurrency.
        std::latch start(1);
        std::vector<std::future<TaskReport>> reports;
        reports.reserve(tasks.size());
        for (const Task& t : sim.tasks()) {
            reports.push_back(std::async(std::launch::async,
                [&sim, &pool, &start, &t, kTimeout] {
                    start.wait();
                    return coordinate_task(sim, pool, t, kTimeout);
                }));
        }
        start.count_down();  // release all coordinators simultaneously

        for (auto& r : reports) results.push_back(r.get());  // join coordinators
    }  // pool destroyed here: joins workers, so every abandoned slow attempt
       // has finished and applied before we inspect the ledger below.

    // ---- Report -----------------------------------------------------------
    std::sort(results.begin(), results.end(),
              [](const TaskReport& a, const TaskReport& b) { return a.id < b.id; });

    Ledger& ledger = sim.ledger();

    g_out.line("");
    g_out.line("=== Per-task outcome (sorted by id) ===");
    int total_attempts = 0, total_retries = 0;
    for (const TaskReport& r : results) {
        total_attempts += r.attempts;
        total_retries += r.attempts - 1;
        const bool applied = ledger.has(r.id);
        std::string status =
            r.confirmed ? (r.attempts == 1 ? "confirmed (first try)"
                                           : "confirmed (via retry)")
                        : "unconfirmed (gave up after max attempts)";
        g_out.line("  task ", r.id, " value=", r.value, "  attempts=",
                   r.attempts, "  [", r.history, "]  -> ", status,
                   applied ? "  effect: applied" : "  effect: none");
    }

    g_out.line("");
    g_out.line("=== Aggregate report ===");
    g_out.line("  tasks submitted        : ", tasks.size());
    g_out.line("  total attempts made    : ", total_attempts);
    g_out.line("  retries (attempts-1)   : ", total_retries);
    g_out.line("  apply() calls (deliveries): ", ledger.apply_attempts());
    g_out.line("  unique effects applied : ", ledger.applied_unique());
    g_out.line("  duplicates suppressed  : ", ledger.duplicates_suppressed());
    g_out.line("  ledger total           : ", ledger.total(),
               "  (expected ", sim.expected_ledger(), ")");

    const bool ledger_ok = ledger.total() == sim.expected_ledger();
    const bool dedup_ok  = ledger.apply_attempts() ==
                           ledger.applied_unique() + ledger.duplicates_suppressed();
    g_out.line("");
    g_out.line("  exactly-once check: ledger==expected -> ",
               ledger_ok ? "PASS" : "FAIL",
               ";  apply_attempts == unique + suppressed -> ",
               dedup_ok ? "PASS" : "FAIL");
    if (ledger.duplicates_suppressed() > 0)
        g_out.line("  idempotency prevented ", ledger.duplicates_suppressed(),
                   " double application(s): at-least-once delivery, "
                   "exactly-once effect.");
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: A Simulated Distributed Task Processor\n";
    std::cout << std::string(72, '=') << "\n";

    curriculum::run_processor_simulation();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. submit() returns a std::future; a coordinator turns that raw\n"
        "     future into a policy via future.wait_for (timeout) + a retry loop.\n"
        "  2. Retries make delivery AT-LEAST-ONCE: the same task id can run and\n"
        "     apply more than once (a slow attempt you abandoned still lands).\n"
        "  3. IDEMPOTENCY converts at-least-once into an EXACTLY-ONCE effect:\n"
        "     apply() records completed ids in a set under a mutex and ignores\n"
        "     any duplicate, so the ledger counts each task's value once.\n"
        "  4. The report proves it: apply()-calls > unique-effects, yet\n"
        "     ledger == expected, and duplicates were suppressed, not applied.\n"
        "  5. A single fixed-seed RNG plan plus wide timing margins make a\n"
        "     randomized, multithreaded run fully reproducible; all threads are\n"
        "     joined (coordinators via future.get, workers via the pool dtor).\n";

    // Extension TODOs (the core above fully works):
    //   TODO: work-stealing deques per worker to cut task-queue contention.
    //   TODO: a circuit breaker that stops retrying a persistently failing task.
    //   TODO: exponential backoff with jitter between retries.
    //   TODO: persist the completed-id set so idempotency survives a restart.
    return 0;
}
