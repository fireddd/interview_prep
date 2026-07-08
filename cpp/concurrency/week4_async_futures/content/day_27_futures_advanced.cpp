#include <chrono>
#include <exception>
#include <future>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>

/*
Day 27: Futures, Promises, and shared_future
============================================

Threads are great at *doing* work in parallel, but eventually one thread needs
the *result* another thread produced -- and it must wait for it without a data
race and without a hand-rolled condition variable each time. The standard's
answer is the future/promise pair. A `std::future<T>` is a one-time handle to a
value that does not exist yet: "the answer will show up here later; call .get()
to wait for it and take it." A `std::promise<T>` is the matching producer end:
the thread computing the answer calls `promise.set_value(x)`, and that value pops
out of the connected future. The promise and future share a heap-allocated
"shared state" that carries the value (or an exception) plus the synchronization,
so `set_value` on one thread happens-before `get()` returning on another. You get
a correct cross-thread handoff with zero explicit locking.

The killer feature over a bare condition variable is that futures also carry
EXCEPTIONS. If the producer's work throws, it can call
`promise.set_exception(std::current_exception())` (or, with `std::async` /
`std::packaged_task`, just let the exception escape the task); the exception is
stored in the shared state, and the consumer's `future.get()` RETHROWS it on the
consumer thread. That means an error in a worker isn't silently lost -- it
surfaces exactly where the caller reads the result, so you can `try/catch` around
`.get()` as if the call had run locally. In an HFT/systems context this is how a
pricing task or an I/O task reports "the symbol was unknown" or "the socket died"
back to the requesting thread without inventing an error channel.

There are three ways to interact with a future's shared state, and interviewers
expect you to distinguish them. `wait()` blocks until the value is ready but does
not consume it. `wait_for(duration)` blocks at most that long and returns a
`std::future_status` -- `ready`, `timeout`, or `deferred` -- so you can poll with
a deadline instead of blocking forever (essential for latency budgets and
liveness checks). `get()` waits AND moves the value out of the shared state; for
a plain `std::future` it is single-shot -- calling `get()` twice is undefined
behavior, because the value was moved out the first time.

When many threads must all read the SAME result, `std::future` is the wrong tool
(only one .get() is allowed, and future is move-only). `std::shared_future<T>` is
the copyable sibling: you call `future.share()` (or construct one), hand a COPY
to each waiter, and every one of them may call `.get()` -- repeatedly -- to read
the same stored value. This is the natural primitive for fan-out: one producer
computes a config/snapshot once, and N consumers each block on their own copy
until it is ready, then all read it. Because they only READ shared state that was
published once, there is no data race.

What you will be able to do after this lesson:
    - Hand a value from a producer thread to a consumer via promise/future.
    - Propagate an exception across a future and catch it at the consumer.
    - Choose between wait(), wait_for()+future_status, and get().
    - Fan a single result out to many threads with shared_future.
    - Explain why future.get() is single-shot but shared_future.get() is not.

Interview checkpoints:
    - "How does an exception thrown in a worker reach the thread that waits?"
    - "What does wait_for return, and how do you use it for a timeout?"
    - "Why is std::future move-only and single-get, but shared_future copyable?"
    - "future vs promise vs packaged_task vs async -- who sets the value?"
*/


namespace curriculum {

// A tiny mutex-guarded print helper is not needed here: every std::cout below is
// executed on the main thread, either before spawning workers or after joining /
// getting from them. Workers communicate results through futures, not cout.

// --- Demo 1: promise/future value handoff across threads -----------------------
// The producer thread owns the promise and sets the value; main holds the future
// and blocks in get() until the value arrives. No mutex, no condition variable.
void demo_promise_future_handoff() {
    std::cout << "Demo 1: promise/future value handoff across threads\n";
    std::promise<int> prom;
    std::future<int> fut = prom.get_future();

    std::thread producer([p = std::move(prom)]() mutable {
        // Pretend this is a real computation done off the main thread.
        int answer = 0;
        for (int i = 1; i <= 100; ++i) answer += i;   // 1..100 = 5050
        p.set_value(answer);                           // publish; unblocks get()
    });

    int result = fut.get();  // blocks until set_value runs on the other thread
    producer.join();
    std::cout << "  consumer received " << result << " (expected 5050)\n";
}

// --- Demo 2: propagating an exception across a future --------------------------
// The producer's work throws. We capture the live exception with
// std::current_exception() and stash it via set_exception; the consumer's get()
// rethrows it, so the error lands on the consumer thread inside a try/catch.
void demo_exception_propagation() {
    std::cout << "\nDemo 2: an exception thrown in a worker resurfaces at get()\n";
    std::promise<int> prom;
    std::future<int> fut = prom.get_future();

    std::thread producer([p = std::move(prom)]() mutable {
        try {
            throw std::runtime_error("symbol not found in book");
        } catch (...) {
            // current_exception() packages whatever is in flight; set_exception
            // stores it in the shared state instead of a value.
            p.set_exception(std::current_exception());
        }
    });

    bool threw = false;
    try {
        int v = fut.get();          // rethrows the runtime_error here
        std::cout << "  got value " << v << " (unexpected)\n";
    } catch (const std::exception& e) {
        threw = true;
        std::cout << "  get() rethrew: \"" << e.what() << "\"\n";
    }
    producer.join();
    std::cout << "  consumer observed an exception: " << std::boolalpha << threw
              << "\n";
}

// --- Demo 3: wait vs wait_for (timed) vs get ----------------------------------
// We use std::async to launch a slow task, then poll it with wait_for to show a
// timeout, then finally block in get(). wait_for returns a future_status we can
// branch on -- this is how you enforce a latency budget instead of blocking.
void demo_wait_variants() {
    std::cout << "\nDemo 3: wait() vs wait_for()+future_status vs get()\n";
    using namespace std::chrono_literals;

    std::future<int> fut = std::async(std::launch::async, [] {
        std::this_thread::sleep_for(120ms);   // simulate a slow computation
        return 42;
    });

    // Poll with a short deadline: expect a timeout because the task needs ~120ms.
    std::future_status st = fut.wait_for(20ms);
    std::cout << "  wait_for(20ms) -> "
              << (st == std::future_status::timeout ? "timeout (not ready yet)"
                  : st == std::future_status::ready ? "ready"
                                                    : "deferred")
              << "\n";

    // Now block until it is genuinely ready (wait() does not consume the value).
    fut.wait();
    std::cout << "  wait() returned; status is now ready\n";

    // get() consumes and moves the value out. After this, the future is empty.
    int v = fut.get();
    std::cout << "  get() -> " << v << " (expected 42); future.valid()="
              << std::boolalpha << fut.valid() << " after get\n";
}

// --- Demo 4: shared_future fan-out to many waiters ----------------------------
// One producer computes a result once; N consumers each hold a COPY of the same
// shared_future and all call get() to read the identical value. future would not
// work here (single get, move-only); shared_future is the fan-out primitive.
void demo_shared_future_fanout() {
    std::cout << "\nDemo 4: shared_future broadcast -- many readers, one result\n";
    std::promise<int> prom;
    std::shared_future<int> shared = prom.get_future().share();

    constexpr int kReaders = 6;
    std::vector<int> observed(kReaders, -1);
    std::vector<std::thread> readers;
    for (int i = 0; i < kReaders; ++i) {
        // Each reader gets its OWN copy of the shared_future (copyable).
        readers.emplace_back([sf = shared, i, &observed] {
            observed[i] = sf.get();   // all block here until set_value below
        });
    }

    // Publish the single result; every reader's get() unblocks with the same 7.
    prom.set_value(7);
    for (auto& r : readers) r.join();

    int sum = std::accumulate(observed.begin(), observed.end(), 0);
    std::cout << "  " << kReaders << " readers each saw the value 7; sum of what"
              << " they observed=" << sum << " (expected " << 7 * kReaders << ")\n";
    // The producer's shared_future copy can still be read -- get() is repeatable.
    std::cout << "  main reads the same shared_future again: " << shared.get()
              << " (shared_future.get() is repeatable, unlike future.get())\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 27: Futures, Promises, and shared_future\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_promise_future_handoff();
    curriculum::demo_exception_propagation();
    curriculum::demo_wait_variants();
    curriculum::demo_shared_future_fanout();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. future<T> = one-time handle to a value produced later; promise<T> is\n"
        "     the producer end. set_value on one thread happens-before get() on\n"
        "     another -- a race-free handoff with no explicit lock.\n"
        "  2. Exceptions ride the same channel: set_exception (or a throwing task)\n"
        "     stores the error, and get() RETHROWS it on the consumer thread.\n"
        "  3. wait() blocks without consuming; wait_for(d) returns a future_status\n"
        "     (ready/timeout/deferred) for deadline-bounded polling; get() waits\n"
        "     AND moves the value out.\n"
        "  4. future.get() is single-shot (move-only, one get -- a second get is\n"
        "     UB). shared_future is copyable and its get() is repeatable.\n"
        "  5. shared_future is the fan-out primitive: one producer sets the value,\n"
        "     N consumers each hold a copy and all read the same result safely.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::future -- the one-time result handle: get(), wait(), and
//   the move-only ownership that makes a second get() undefined behavior
//   https://en.cppreference.com/w/cpp/thread/future
// - cppreference: std::promise -- the producer end whose set_value /
//   set_exception pushes into the shared state the future reads
//   https://en.cppreference.com/w/cpp/thread/promise
// - cppreference: std::shared_future -- the copyable, repeatably-gotten future
//   that fans one result out to N waiting consumers
//   https://en.cppreference.com/w/cpp/thread/shared_future
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.4 -- waiting
//   for events with futures/promises and passing exceptions between threads.
// =============================================================================
