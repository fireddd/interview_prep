#include <chrono>
#include <future>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

/*
Day 32: Packaged Tasks and gather / when_all
============================================

A `std::future<T>` is a one-time mailbox: some other thread will eventually drop
a value (or an exception) of type T into it, and you call `.get()` to take the
value out, blocking until it arrives. Yesterday you produced futures with
`std::async`. Today we produce them a second way -- `std::packaged_task` -- and
then build the fan-out/fan-in helper you reach for constantly in real systems:
`gather` (some languages call it `when_all`).

A `std::packaged_task<Sig>` wraps a callable (a function, lambda, functor) whose
signature is `Sig`, e.g. `packaged_task<int(int)>`. It does two jobs at once.
First, before you run it, you ask it for its future via `.get_future()` -- that
is the mailbox where its return value will land. Second, the task object is
itself callable: when some thread invokes `task(args...)`, the wrapped callable
runs, and whatever it returns (or throws) is stored into that future. The point
is separation of concerns: you can hold the future here, hand the task to a
different thread (or a thread pool) to actually execute, and later collect the
result. `packaged_task` is move-only (it owns the callable and the shared result
state), so you `std::move` it onto the thread rather than copying it.

"Fan-out" means launching N independent pieces of work; "fan-in" means waiting
for all N and combining their results. The subtlety that trips people up: the N
tasks finish in an unpredictable ORDER, but you almost always want the results
back in the SAME order as the inputs -- result[i] must correspond to task i.
Our `gather` takes a `vector<future<T>>` and returns a `vector<T>` where slot i
holds `futures[i].get()`. Because we index by position rather than by "whoever
finished first," order is preserved for free: we simply walk the vector in order
and call `.get()` on each. `.get()` blocks until that specific future is ready,
so after the loop every result is present and correctly placed.

Exceptions ride the same rails. If task i throws, that exception is captured in
future i and re-thrown the moment you call `futures[i].get()`. So `gather`
propagates the first failing task's exception out of the loop -- you get either
all results or an exception, never a half-filled vector with silent gaps. That
is exactly the behavior you want from a fan-in primitive.

What you will be able to do after this lesson:
    - Wrap a callable in std::packaged_task and retrieve its future.
    - Move a packaged_task onto a std::thread and collect the result.
    - Write a generic gather(vector<future<T>>) -> vector<T> preserving order.
    - Write a void when_all(vector<future<void>>) that just waits.
    - Explain how and when a task's exception surfaces during gather.

Interview checkpoints:
    - "What does packaged_task give you that a bare lambda + thread does not?"
    - "You fan out 100 tasks; how do you get results back in input order?"
    - "One task in your gather throws. What does the caller observe?"
    - "packaged_task vs a latch for 'wait for N tasks' -- when each?"
*/

namespace curriculum {

// A tiny mutex-guarded print helper. std::syncstream may be absent on this
// libc++, so we serialize whole lines through one mutex to keep interleaved
// thread output readable. The mutex protects std::cout (the shared datum); its
// invariant is "one full line is written without another thread interleaving."
std::mutex g_cout_mtx;
template <class... Args>
void say(Args&&... args) {
    std::scoped_lock lock(g_cout_mtx);
    (std::cout << ... << args) << '\n';
}

// --- The fan-in helper -------------------------------------------------------
// gather: wait on every future, return results in the SAME order as the input.
// We move the vector in (futures are move-only) and index by position, so
// result[i] == futures[i].get(). .get() blocks per-future; after the loop all
// results are placed. If any future holds an exception, .get() rethrows it here
// and gather propagates it -- the caller sees all-or-throw, never a partial.
template <class T>
std::vector<T> gather(std::vector<std::future<T>> futures) {
    std::vector<T> results;
    results.reserve(futures.size());
    for (auto& f : futures) {
        results.push_back(f.get());  // blocks until this specific task is done
    }
    return results;
}

// when_all<void>: the same idea when the tasks return nothing. We only need the
// synchronization ("all N are done"), so we .get() each future for its side of
// the happens-before edge (and to surface any exception) but keep no results.
void when_all(std::vector<std::future<void>> futures) {
    for (auto& f : futures) {
        f.get();
    }
}

// --- Demo 1: one packaged_task, run on one thread ----------------------------
// The smallest complete picture: build a task, take its future, move the task to
// a worker thread, run it there, read the result here.
void demo_single_packaged_task() {
    say("Demo 1: a single packaged_task moved onto a worker thread");

    // A task that squares an int. Signature int(int): returns int, takes int.
    std::packaged_task<int(int)> task([](int x) {
        return x * x;
    });

    // The mailbox for this task's return value. Grab it BEFORE moving the task.
    std::future<int> result = task.get_future();

    // Move the task onto a thread and invoke it there with argument 7.
    // packaged_task is move-only, so std::move is required, not a copy.
    std::thread worker(std::move(task), 7);

    // .get() blocks until the worker has run the task and stored 49.
    int value = result.get();
    worker.join();  // always join before the thread object is destroyed

    say("  task(7) delivered ", value, " through its future (expected 49)");
}

// --- Demo 2: fan-out N tasks, fan-in with gather, verify ORDER ---------------
// We create N tasks where task i computes i*10. We deliberately make LATER tasks
// finish FASTER (task i sleeps for (kN-i)*5 ms), so completion order is reversed
// from input order. gather must still return {0,10,20,...} in input order.
void demo_gather_preserves_order() {
    say("Demo 2: fan out N tasks (later ones finish first), gather in order");

    constexpr int kN = 6;
    std::vector<std::future<int>> futures;
    std::vector<std::thread> workers;
    futures.reserve(kN);
    workers.reserve(kN);

    for (int i = 0; i < kN; ++i) {
        std::packaged_task<int(int)> task([](int idx) {
            // Later indices sleep less, so they complete earlier -- proving that
            // gather orders by input position, not by finish time.
            int sleep_ms = (kN - idx) * 5;
            std::this_thread::sleep_for(std::chrono::milliseconds(sleep_ms));
            return idx * 10;
        });
        futures.push_back(task.get_future());
        workers.emplace_back(std::move(task), i);
    }

    // Fan-in. Results come back indexed by input position, so slot i == i*10.
    std::vector<int> results = gather(std::move(futures));
    for (auto& w : workers) w.join();

    std::string rendered;
    bool ordered = true;
    for (int i = 0; i < kN; ++i) {
        rendered += std::to_string(results[i]);
        if (i + 1 < kN) rendered += ", ";
        if (results[i] != i * 10) ordered = false;
    }
    say("  gather returned [", rendered, "] -> ",
        (ordered ? "correct input order" : "WRONG ORDER"));
}

// --- Demo 3: exception propagation through gather ----------------------------
// Task 2 throws. gather calls .get() in order; when it reaches future 2 the
// stored exception is re-thrown, and gather propagates it. The caller sees the
// throw, not a partially filled vector. This is the all-or-throw contract.
void demo_gather_exception() {
    say("Demo 3: a task throws; gather rethrows on .get()");

    constexpr int kN = 4;
    std::vector<std::future<int>> futures;
    std::vector<std::thread> workers;

    for (int i = 0; i < kN; ++i) {
        std::packaged_task<int(int)> task([](int idx) -> int {
            if (idx == 2) {
                throw std::runtime_error("task 2 failed");
            }
            return idx;
        });
        futures.push_back(task.get_future());
        workers.emplace_back(std::move(task), i);
    }

    // Join first so all tasks have run and stored their result-or-exception;
    // then gather. (Joining before gather is fine: .get() still delivers the
    // stored values/exceptions.)
    for (auto& w : workers) w.join();

    try {
        std::vector<int> results = gather(std::move(futures));
        say("  unexpected: gather returned ", results.size(), " results");
    } catch (const std::exception& e) {
        say("  gather threw: \"", e.what(), "\" -- caller gets all-or-throw");
    }
}

// --- Demo 4: when_all<void>, coordination without results --------------------
// Three side-effect-only tasks. We only need to know they all finished.
void demo_when_all_void() {
    say("Demo 4: when_all on void tasks -- wait for completion, no results");

    std::vector<std::future<void>> futures;
    std::vector<std::thread> workers;
    for (int i = 0; i < 3; ++i) {
        std::packaged_task<void()> task([i] {
            std::this_thread::sleep_for(std::chrono::milliseconds(5 * (i + 1)));
            // side effect only -- e.g. flush a buffer, ping a service
        });
        futures.push_back(task.get_future());
        workers.emplace_back(std::move(task));
    }

    when_all(std::move(futures));  // returns only after all three finished
    for (auto& w : workers) w.join();
    say("  when_all returned: all 3 void tasks are done");
}

// --- Demo 5: futures vs a latch for "wait for N tasks" -----------------------
// Both can express "block until N workers finish." The trade-off:
//   - Collecting futures gives you each task's RESULT and propagates exceptions.
//   - A std::latch (Day 33) is a lighter count-down when you only need "all
//     done" with no per-task result and no exception plumbing.
// This demo only contrasts them in prose; the latch mechanism itself is built
// and run in Day 33.
void demo_futures_vs_latch_contrast() {
    say("Demo 5: futures vs latch for 'wait for N tasks' (contrast)");
    say("  futures : gather -> vector<T> of results, rethrows task exceptions,");
    say("            slot i maps to task i (ordered fan-in).");
    say("  latch   : one atomic counter; workers count_down(), waiter blocks");
    say("            until zero. No results, no exceptions -- just 'all done'.");
    say("  Rule of thumb: need the answers or error handling? futures. Only");
    say("  need a completion barrier? a latch is cheaper. (See Day 33.)");
}

}  // namespace curriculum

int main() {
    std::cout << "Day 32: Packaged Tasks and gather / when_all\n";
    std::cout << std::string(72, '=') << "\n";

    curriculum::demo_single_packaged_task();
    std::cout << '\n';
    curriculum::demo_gather_preserves_order();
    std::cout << '\n';
    curriculum::demo_gather_exception();
    std::cout << '\n';
    curriculum::demo_when_all_void();
    std::cout << '\n';
    curriculum::demo_futures_vs_latch_contrast();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. packaged_task<Sig> wraps a callable; get_future() hands you the\n"
        "     mailbox, and invoking task(args) stores the result/exception there.\n"
        "  2. packaged_task is move-only: std::move it onto the worker thread.\n"
        "  3. gather(vector<future<T>>) -> vector<T> preserves INPUT order by\n"
        "     indexing position and calling .get() per future in sequence.\n"
        "  4. .get() rethrows a task's stored exception, so gather is all-or-\n"
        "     throw: you get every result or the first failure, never a partial.\n"
        "  5. when_all<void> keeps only the synchronization -- wait for all N.\n"
        "  6. Prefer futures when you need results/exceptions; prefer a latch\n"
        "     (Day 33) when you only need 'all N finished'.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::packaged_task -- the second way to make a future: bind a
//   callable to a future you can hand off and invoke on any thread you choose
//   https://en.cppreference.com/w/cpp/thread/packaged_task
// - cppreference: std::future -- the handle whose get() re-throws the task's
//   exception, the semantics your gather / when_all must preserve per element
//   https://en.cppreference.com/w/cpp/thread/future
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 -- futures,
//   packaged_task, and composing many results (the when_all-style fan-in).
// =============================================================================
