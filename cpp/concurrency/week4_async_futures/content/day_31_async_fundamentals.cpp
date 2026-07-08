#include <algorithm>
#include <atomic>
#include <chrono>
#include <future>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

/*
Day 31: std::async and Launch Policies
======================================

std::async is the highest-level way to run a function "somewhere else" and get a
std::future back for its result. You hand it a callable; it returns a
future<T>; later you call future.get() to receive the value (or have any thrown
exception re-thrown to you). It looks trivial, and that is exactly why it hides
two traps that interviewers love.

Trap one is the LAUNCH POLICY -- the first argument that decides *when and where*
your callable runs. std::launch::async means "run it on a new thread, starting
now": the work happens in the background while you do other things. std::launch::
deferred means "do not run it yet; run it lazily on the calling thread the moment
someone calls .get() or .wait()". A deferred task is not concurrency at all -- it
is a delayed synchronous call. If you never touch the future, a deferred task
NEVER RUNS. We demonstrate that below with a side-effect flag that stays false
until get() is called. The dangerous part: the default, std::async(f) with no
policy, is defined as async|deferred, meaning the implementation may pick either.
So the "same" code might run in parallel on one machine and sequentially on
another, and a deferred task pinned behind a get() you forgot to call silently
does nothing. Always pass an explicit policy in real code.

Trap two is the BLOCKING DESTRUCTOR. The future returned by std::async with the
async policy is special: when that future is destroyed, its destructor BLOCKS
until the task finishes (this is a deliberate C++11 rule so a background task
cannot outlive the objects it references). The consequence bites hard. If you
write `std::async(std::launch::async, work);` as a bare statement, the returned
future is a temporary that is destroyed at the end of that full expression -- so
the "background" task is joined immediately, and your loop runs one task at a
time, fully sequential, despite looking parallel. The fix is to STORE the futures
(e.g. in a vector) and destroy them only after you have launched every task; then
they truly overlap. We prove this with wall-clock timing: the stored-future loop
runs in roughly one sleep interval, while the discarded-temporary loop takes
about the sum of all the sleeps.

Mental model to carry away: a future is an ownership handle to an in-flight
result. get() is the join point where the producing thread's writes become
visible to you (a happens-before edge). Launch policy controls *whether* there is
a producing thread at all, and the async-future destructor is a hidden join you
must place deliberately.

What you will be able to do after this lesson:
    - Use std::async with an explicit launch policy and read the future.
    - Detect at runtime whether a task ran deferred (lazy) or on a new thread.
    - Explain why the default policy is a portability and correctness hazard.
    - Fan out a vector<future<T>> and fan in by summing the results.
    - Recognize and fix the discarded-temporary bug that serializes std::async.

Interview checkpoints:
    - "What is the difference between launch::async and launch::deferred?"
    - "Why can `std::async(f);` on a line by itself run sequentially?"
    - "When does the destructor of a future block, and why was that decided?"
    - "How do you detect a deferred future without running its side effects?"
*/


namespace curriculum {

// Thread-safe line printer (std::syncstream may be missing on libc++).
void logline(const std::string& s) {
    static std::mutex io_mu;
    std::scoped_lock lock(io_mu);
    std::cout << s << '\n';
}

using Clock = std::chrono::steady_clock;

long long ms_since(Clock::time_point start) {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
               Clock::now() - start)
        .count();
}

// --- Demo 1: async vs deferred, and "deferred does not run until touched" ----
void demo_launch_policies() {
    logline("Demo 1: launch::async runs now; launch::deferred runs lazily");

    const std::thread::id caller = std::this_thread::get_id();

    // async: the task starts on a new thread immediately.
    std::future<std::thread::id> a =
        std::async(std::launch::async,
                   [] { return std::this_thread::get_id(); });
    const std::thread::id async_ran_on = a.get();
    logline(std::string("  async task ran on a DIFFERENT thread: ") +
            (async_ran_on != caller ? "yes" : "no"));

    // deferred: prove it has NOT run before we touch the future.
    std::atomic<bool> ran{false};
    std::future<std::thread::id> d =
        std::async(std::launch::deferred, [&ran] {
            ran.store(true, std::memory_order_relaxed);
            return std::this_thread::get_id();
        });
    logline(std::string("  before get(): deferred task has run? ") +
            (ran.load() ? "yes" : "no (correct -- it is lazy)"));
    const std::thread::id deferred_ran_on = d.get();  // NOW it runs
    logline(std::string("  after  get(): deferred task has run? ") +
            (ran.load() ? "yes (ran on the CALLING thread)" : "no"));
    logline(std::string("  deferred ran on the calling thread: ") +
            (deferred_ran_on == caller ? "yes" : "no"));
}

// --- Demo 2: the default policy is implementation-defined --------------------
// You can ask a future whether it is deferred WITHOUT running it, by polling
// with a zero-length wait: wait_for(0s) returns future_status::deferred for a
// deferred task, and ready/timeout otherwise. This is how you defensively detect
// the trap the default policy can spring on you.
void demo_default_policy_danger() {
    logline("Demo 2: std::async(f) default policy = async|deferred (impl picks)");

    auto is_deferred = [](std::future<int>& f) {
        return f.wait_for(std::chrono::seconds(0)) ==
               std::future_status::deferred;
    };

    std::future<int> def = std::async(std::launch::deferred, [] { return 7; });
    std::future<int> asy = std::async(std::launch::async, [] { return 7; });

    logline(std::string("  explicitly deferred detected as deferred: ") +
            (is_deferred(def) ? "yes" : "no"));
    logline(std::string("  explicitly async detected as deferred:    ") +
            (is_deferred(asy) ? "yes" : "no"));
    logline("  Lesson: never rely on the default; pass an explicit policy so a\n"
            "  forgotten get() cannot silently skip a deferred task's work.");
    def.get();
    asy.get();
}

// --- Demo 3: fan-out / fan-in with a vector<future<int>> ---------------------
void demo_fan_out_sum() {
    logline("Demo 3: fan out N async tasks into a vector, fan in by summing");
    constexpr int N = 16;
    std::vector<std::future<int>> futures;
    futures.reserve(N);
    for (int i = 1; i <= N; ++i) {
        futures.push_back(
            std::async(std::launch::async, [i] { return i * i; }));
    }
    int total = 0;
    for (auto& f : futures) total += f.get();  // fan-in
    const int expected = N * (N + 1) * (2 * N + 1) / 6;
    logline("  sum of squares 1.." + std::to_string(N) + " = " +
            std::to_string(total) + " (expected " + std::to_string(expected) +
            ") -> " + (total == expected ? "OK" : "MISMATCH"));
}

// --- Demo 4: the blocking-destructor gotcha, measured ------------------------
// Same work, two shapes. STORED futures overlap (parallel). DISCARDED temporaries
// each block in their destructor at the end of the statement, forcing sequential
// execution. We time both and show stored is much faster.
void demo_blocking_destructor() {
    logline("Demo 4: stored futures run in parallel; discarded temporaries do not");

    unsigned hw = std::thread::hardware_concurrency();
    if (hw == 0) hw = 4;
    const int tasks = std::max(4u, hw);      // fit within available cores
    const auto nap = std::chrono::milliseconds(20);
    auto work = [nap] { std::this_thread::sleep_for(nap); return 1; };

    // Parallel: launch all, store futures, THEN get. Destruction happens after
    // every task has already been started, so they overlapped.
    auto t0 = Clock::now();
    {
        std::vector<std::future<int>> futs;
        futs.reserve(tasks);
        for (int i = 0; i < tasks; ++i)
            futs.push_back(std::async(std::launch::async, work));
        for (auto& f : futs) f.get();
    }
    const long long parallel_ms = ms_since(t0);

    // Sequential: each std::async(...) is a discarded temporary. Its future is
    // destroyed at the semicolon, and that destructor blocks until the task
    // finishes -- so iteration k+1 cannot start until iteration k is done.
    auto t1 = Clock::now();
    for (int i = 0; i < tasks; ++i) {
        // std::async is [[nodiscard]]; the (void) only silences that warning.
        // The temporary future is still created and destroyed at this ';', and
        // that blocking destructor is exactly what serializes the loop.
        (void)std::async(std::launch::async, work);
    }
    const long long sequential_ms = ms_since(t1);

    logline("  tasks=" + std::to_string(tasks) + " sleep=20ms each");
    logline("  stored futures (parallel):     " + std::to_string(parallel_ms) +
            " ms");
    logline("  discarded temporaries (serial): " + std::to_string(sequential_ms) +
            " ms");
    logline(std::string("  parallel meaningfully faster: ") +
            (sequential_ms > parallel_ms * 3 / 2 ? "yes (as expected)"
                                                 : "inconclusive on this run"));
}

}  // namespace curriculum


int main() {
    std::cout << "Day 31: std::async and Launch Policies\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_launch_policies();
    std::cout << '\n';
    curriculum::demo_default_policy_danger();
    std::cout << '\n';
    curriculum::demo_fan_out_sum();
    std::cout << '\n';
    curriculum::demo_blocking_destructor();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. launch::async runs the task on a new thread NOW; launch::deferred\n"
        "     runs it lazily on the CALLING thread at the first get()/wait().\n"
        "  2. A deferred task that is never touched never runs. Detect deferred\n"
        "     without side effects via future.wait_for(0s) == deferred.\n"
        "  3. The default std::async(f) is async|deferred -- the implementation\n"
        "     chooses. Always pass an explicit policy in real code.\n"
        "  4. The future from launch::async has a BLOCKING destructor: it joins\n"
        "     the task. A discarded `std::async(...);` temporary therefore runs\n"
        "     SEQUENTIALLY. Store futures to get real parallelism.\n"
        "  5. future.get() is the join point and the happens-before edge: it\n"
        "     surfaces the task's result and re-throws any exception it threw.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::async -- how it launches work and returns a future, plus
//   the notorious rule that the returned future's dtor BLOCKS till it ends
//   https://en.cppreference.com/w/cpp/thread/async
// - cppreference: std::launch -- the async vs deferred policies, and why the
//   default (async|deferred) leaves the scheduler free to defer your task
//   https://en.cppreference.com/w/cpp/thread/launch
// - Scott Meyers, "Effective Modern C++", Items 35-36 -- prefer task-based over
//   thread-based programming; beware the default launch policy's traps.
// =============================================================================
