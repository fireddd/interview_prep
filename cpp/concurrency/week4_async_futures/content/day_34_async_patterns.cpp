#include <atomic>
#include <chrono>
#include <condition_variable>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <queue>
#include <stop_token>
#include <string>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Day 34: Async Composition -- Continuations, Timeouts, Cancellation
==================================================================

You already know how to *start* asynchronous work: hand a callable to
std::async or push a task onto a thread pool and get back a std::future<T>
(a handle you can later .get() to block until the result is ready). The hard
part of real systems is not starting one task -- it is *composing* many:
"when this finishes, do that", "give up if it takes too long", and "stop this
cleanly when I no longer need the answer". Those three shapes -- continuation,
timeout, cancellation -- are the grammar of async programming, and this lesson
builds each one from primitives you can hold in your hand.

(a) CONTINUATION. A continuation is follow-up work chained onto an existing
future: "compute A, and *when A is ready* feed it to B, and *when B is ready*
feed it to C." Standard C++ futures do not have a .then() member (it was
proposed for the Concurrency TS but never landed in std). So we build it: given
a future<T> and a function f, we schedule a task on a thread pool that blocks on
the input future's .get(), calls f on the value, and stores f's result into a
new promise -- handing back a future<U> for the chained result. A promise<U> is
the write-end of a future: you set_value on the promise and whoever holds the
matching future observes it. Chaining these lets us express load -> transform ->
reduce as data flowing through futures, with the pool doing the work.

(b) TIMEOUT. future.get() blocks forever; that is a liability when the producer
might be slow or wedged. future.wait_for(duration) instead returns a
std::future_status: `ready` (the value is available now), `timeout` (the
duration elapsed first), or `deferred` (a lazy std::async task that has not
started -- it only runs when you .get() it). The pattern is: wait_for the
budget; if ready, take the real result; if timeout, do NOT block -- proceed with
a fallback. Note the future is still valid after a timeout; the work keeps
running in the background, so a real system also needs cancellation (below) to
stop paying for a result it abandoned.

(c) COOPERATIVE CANCELLATION. C++ gives you no safe way to forcibly kill a
thread. There is no std::thread::kill, and for good reason: a thread murdered
mid-operation might hold a locked mutex (now permanently locked), own a
half-updated data structure (now corrupt), or leak a resource it was about to
release. Cancellation must be *cooperative*: the worker periodically checks a
flag and, when it sees a stop request, unwinds normally -- running its
destructors, releasing its locks, returning cleanly. C++20 packages this as
std::stop_source (the requester) and std::stop_token (the observer the worker
polls via stop_requested()). A std::jthread carries its own stop_source and
requests stop automatically in its destructor, so it always joins cleanly.

What you will be able to do after this lesson:
    - Build a minimal fixed-size thread pool that runs std::function<void()> tasks.
    - Implement then(pool, future<T>, f) -> future<U> and chain load/transform/reduce.
    - Use wait_for to enforce a deadline and fall back instead of blocking forever.
    - Cancel a long-running worker cooperatively with std::stop_token and join it.

Interview checkpoints:
    - "std::future has no .then(). How would you add continuations?"
    - "What are the three std::future_status values and when does each occur?"
    - "Why can't you just kill a thread that is taking too long? What do you do instead?"
    - "After wait_for returns timeout, is the future still valid? Is the work still running?"
*/


namespace curriculum {

// A mutex-guarded print helper. std::cout is not synchronized: two threads
// writing at once can interleave characters. libc++ here lacks std::osyncstream,
// so we serialize whole lines behind one mutex. This is for tidy output only,
// never for correctness of the algorithms below.
std::mutex g_cout_mu;
template <class... Args>
void say(Args&&... args) {
    std::scoped_lock lk(g_cout_mu);
    (std::cout << ... << args) << '\n';
}

// --- A tiny fixed-size thread pool -------------------------------------------
// Invariant: tasks_ (the work queue) and done_ are only touched while holding
// mu_. Worker threads sleep on cv_ until either a task arrives or shutdown is
// requested. enqueue() returns a future<R> for the task's result so callers can
// wait on it -- this is the hook our then() continuation uses.
class ThreadPool {
public:
    explicit ThreadPool(unsigned n) {
        for (unsigned i = 0; i < n; ++i)
            workers_.emplace_back([this] { worker_loop(); });
    }

    ~ThreadPool() {
        {
            std::scoped_lock lk(mu_);
            done_ = true;
        }
        cv_.notify_all();
        for (auto& w : workers_) w.join();  // always join
    }

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;

    // Submit f() and get a future for its result. We wrap f in a
    // packaged_task<R()> -- a callable that, when invoked, runs f and pushes its
    // return value into an associated future. We move the packaged_task into a
    // std::function<void()> queue entry via a shared_ptr because packaged_task
    // is move-only and std::function requires a copyable target.
    template <class F>
    auto enqueue(F f) -> std::future<decltype(f())> {
        using R = decltype(f());
        auto task = std::make_shared<std::packaged_task<R()>>(std::move(f));
        std::future<R> fut = task->get_future();
        {
            std::scoped_lock lk(mu_);
            tasks_.emplace([task] { (*task)(); });
        }
        cv_.notify_one();
        return fut;
    }

private:
    void worker_loop() {
        for (;;) {
            std::function<void()> job;
            {
                std::unique_lock lk(mu_);
                cv_.wait(lk, [this] { return done_ || !tasks_.empty(); });
                if (done_ && tasks_.empty()) return;
                job = std::move(tasks_.front());
                tasks_.pop();
            }
            job();  // run outside the lock so other workers can proceed
        }
    }

    std::mutex mu_;
    std::condition_variable cv_;
    std::queue<std::function<void()>> tasks_;
    std::vector<std::thread> workers_;
    bool done_ = false;
};

// --- The continuation combinator ---------------------------------------------
// then(pool, fut, f): schedule "when fut is ready, call f(fut.get())" on the
// pool, and return a future for f's result. The scheduled task blocks on
// fut.get() (which is cheap if fut is already done, or waits otherwise), so the
// pool thread is only busy once the input exists. Chaining then() calls builds
// a pipeline where each stage's output future is the next stage's input.
template <class T, class F>
auto then(ThreadPool& pool, std::future<T> fut, F f)
        -> std::future<decltype(f(std::declval<T>()))> {
    // Capture the input future by moving it into the task (futures are move-only).
    return pool.enqueue([fut = std::move(fut), f = std::move(f)]() mutable {
        T value = fut.get();   // block until the previous stage published its result
        return f(std::move(value));
    });
}

// Demo (a): chain load -> transform -> reduce entirely through futures.
void demo_continuations() {
    say("Demo (a): continuations -- load -> transform -> reduce via then()");
    ThreadPool pool(4);

    // Stage 0: "load" a vector of numbers (pretend this is I/O).
    std::future<std::vector<int>> loaded = pool.enqueue([] {
        return std::vector<int>{1, 2, 3, 4, 5};
    });

    // Stage 1: transform -- square each element. Runs when 'loaded' is ready.
    std::future<std::vector<int>> squared =
        then(pool, std::move(loaded), [](std::vector<int> v) {
            for (int& x : v) x *= x;
            return v;
        });

    // Stage 2: reduce -- sum the squares. Runs when 'squared' is ready.
    std::future<long long> total =
        then(pool, std::move(squared), [](std::vector<int> v) {
            long long s = 0;
            for (int x : v) s += x;
            return s;
        });

    long long result = total.get();  // block once, at the end of the pipeline
    // 1 + 4 + 9 + 16 + 25 = 55
    say("  pipeline result = ", result, " (expected 55) -> ",
        (result == 55 ? "OK" : "WRONG"));
}

// --- Timeouts -----------------------------------------------------------------
// wait_with_timeout: wait at most 'budget' for fut. Return true if the value
// arrived (caller may then safely .get() without blocking), false on timeout.
template <class T>
bool wait_with_timeout(std::future<T>& fut, std::chrono::milliseconds budget) {
    return fut.wait_for(budget) == std::future_status::ready;
}

// Demo (b): one task beats the deadline (ready), one blows it (timeout+fallback).
void demo_timeouts() {
    say("Demo (b): timeouts -- wait_for returns ready vs timeout");

    // Fast task: finishes well within a generous budget.
    std::future<int> fast = std::async(std::launch::async, [] {
        std::this_thread::sleep_for(20ms);
        return 42;
    });
    bool fast_ready = wait_with_timeout(fast, 500ms);
    // The budget (500ms) dwarfs the work (20ms), so this is robust, not a race.
    int fast_value = fast_ready ? fast.get() : -1;
    say("  fast task within 500ms budget: ready=", fast_ready,
        " value=", fast_value, " -> ",
        (fast_ready && fast_value == 42 ? "OK" : "WRONG"));

    // Slow task: deliberately outlives a tiny budget. We do NOT block on it; we
    // fall back. The task keeps running in the background -- which is exactly why
    // abandoning results needs real cancellation (Demo c), not just a timeout.
    std::future<int> slow = std::async(std::launch::async, [] {
        std::this_thread::sleep_for(300ms);
        return 99;
    });
    bool slow_ready = wait_with_timeout(slow, 20ms);
    int used = slow_ready ? slow.get() : -1;  // -1 is our fallback value
    say("  slow task within 20ms budget: ready=", slow_ready,
        " -> using fallback value ", used,
        " (", (!slow_ready ? "OK, timed out" : "unexpected"), ")");
    // The future is still valid; we must still reap it before it is destroyed,
    // otherwise ~future would block on the running task anyway. Reap it now.
    slow.get();
    say("  (reaped the background slow task so its thread joins cleanly)");
}

// --- Cooperative cancellation -------------------------------------------------
// A cancellable counter: count upward, but check the stop_token every iteration
// and return early if stop was requested. The return value is how far it got.
long long cancellable_count(std::stop_token token, long long limit) {
    long long i = 0;
    for (; i < limit; ++i) {
        if (token.stop_requested()) break;  // the cooperative checkpoint
        // Real work would go here; we sleep a hair so a stop can land mid-run.
        std::this_thread::sleep_for(1ms);
    }
    return i;  // how many iterations completed before we stopped or finished
}

// Demo (c): request stop and watch the worker observe it and unwind cleanly.
void demo_cancellation() {
    say("Demo (c): cooperative cancellation via std::stop_source/stop_token");

    std::stop_source src;
    std::atomic<long long> reached{-1};

    // Launch a worker that would count to a million (~1000s at 1ms each) unless
    // cancelled. A std::jthread would also work; we use a plain thread + explicit
    // stop_source here to show the two halves separately.
    std::thread worker([token = src.get_token(), &reached] {
        reached.store(cancellable_count(token, 1'000'000));
    });

    std::this_thread::sleep_for(30ms);  // let it make some progress
    src.request_stop();                 // ask it to stop
    worker.join();                      // it unwinds and returns; we join it

    long long got = reached.load();
    say("  worker was asked to stop and exited after ", got,
        " iterations (far below 1,000,000) -> ",
        (got >= 0 && got < 1'000'000 ? "OK, stopped cooperatively" : "WRONG"));
    say("  Contrast: there is NO std::thread::kill. Forcibly killing a thread"
        " mid-op would leak locks/resources and corrupt shared state, so std C++"
        " only offers this poll-and-unwind model.");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 34: Async Composition -- Continuations, Timeouts, Cancellation\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_continuations();
    std::cout << '\n';
    curriculum::demo_timeouts();
    std::cout << '\n';
    curriculum::demo_cancellation();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A continuation is chained work: then(pool, fut, f) schedules f on\n"
        "     the pool to run when fut is ready and returns a future<U>. Standard\n"
        "     std::future has no .then(); you build it from packaged_task+promise.\n"
        "  2. future.wait_for(d) returns ready / timeout / deferred. On timeout the\n"
        "     future stays valid and the work keeps running -- proceed with a\n"
        "     fallback instead of blocking, but reap or cancel the task.\n"
        "  3. There is no safe forcible thread kill: a murdered thread leaks locks\n"
        "     and corrupts state. Cancellation is cooperative -- the worker polls\n"
        "     stop_requested() and unwinds cleanly.\n"
        "  4. std::stop_source requests, std::stop_token observes; std::jthread\n"
        "     wires them up and requests stop in its destructor so it joins clean.\n"
        "  5. Timeout and cancellation are complementary: wait_for stops YOU from\n"
        "     waiting; stop_token stops the WORKER from working.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::stop_token / std::stop_source -- the cooperative
//   cancellation channel: the worker polls stop_requested() and bows out
//   https://en.cppreference.com/w/cpp/thread/stop_token
// - cppreference: std::jthread -- owns a stop_source and requests stop in its
//   destructor, so scope exit cleanly cancels and joins the worker
//   https://en.cppreference.com/w/cpp/thread/jthread
// - cppreference: std::future::wait_for -- the timeout side: wait for a result
//   but give up after a duration (returns future_status::timeout), not forever
//   https://en.cppreference.com/w/cpp/thread/future/wait_for
// =============================================================================
