#include <atomic>
#include <chrono>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

using namespace std::chrono_literals;

/*
Day 2: Threading Basics -- Constructing and Managing std::thread
================================================================

Day 1 showed threads share memory. Today is the mechanics of the `std::thread`
handle itself: how you start one, hand it data, get results back, and shut it
down without corrupting your program. These are the details interviewers use to
tell "has used threads" from "has read about threads".

Four things you must internalize:

  1. HOW ARGUMENTS ARE PASSED. `std::thread t(f, a, b)` DECAY-COPIES a and b into
     storage the thread owns, then calls f(copy_of_a, copy_of_b). Even if f
     takes `int&`, the thread passes a *copy*, so f cannot write back to your
     variable -- and the code won't even compile for a non-const reference
     unless you opt in with `std::ref(x)`, which wraps a real reference. Pass by
     value for isolation; pass `std::ref` when you deliberately want shared
     mutable state (and then you owe it synchronization).

  2. GETTING RESULTS OUT. `std::thread` cannot return a value. The classic way is
     to write into a captured variable (made safe by the join() barrier below),
     or use `std::future`/`promise` (later in the track). We show the captured-
     result pattern.

  3. LIFECYCLE AND JOINABILITY. A thread is JOINABLE from construction until you
     `join()` (block until it finishes) or `detach()` (sever the handle, let it
     run on its own). If a joinable thread's destructor runs -- e.g. you forgot
     to join -- `std::thread::~thread()` calls `std::terminate()` and kills the
     process. This is deliberate: the alternative (silently joining or detaching)
     hides bugs. So: every std::thread must be joined or detached on every path.

  4. std::jthread (C++20) fixes the footgun: its destructor auto-joins, and it
     carries a `std::stop_token` so you can ask it to stop cooperatively. Prefer
     jthread. DETACH is the sharp knife: a detached thread outlives the scope
     that launched it, so any reference it captured to a local is a dangling
     use-after-free waiting to happen.

std::thread is MOVE-ONLY (copyable would imply two owners of one OS thread --
who joins it?). You move it into a vector; you never copy it.

What you will be able to do after this lesson:
    - Pass data by value vs std::ref and predict what the thread sees.
    - Return a result from a worker and read it after join().
    - Explain what join() guarantees and why a missed join terminates.
    - Use std::jthread's auto-join and stop_token; name the detach hazard.

Interview checkpoints:
    - "Walk the std::thread lifecycle. What if a joinable thread is destroyed?"
    - "join vs detach -- give a detach that use-after-frees a captured ref."
    - "std::thread is move-only. Why? What breaks if it were copyable?"
    - "Pass a local by reference into a thread -- what's the danger, and how do
       std::ref and value-capture change it?"
*/


namespace curriculum {

// --- Demo 1: by value vs std::ref --------------------------------------------
// add_to takes an int& and adds. Called with a value-copy it mutates the copy
// (caller unaffected); called via std::ref it mutates the caller's variable.
void add_to(int& target, int amount) { target += amount; }

void demo_pass_by_value_vs_ref() {
    std::cout << "Demo 1: passing args by value vs std::ref\n";

    int by_value = 100;
    // Without std::ref the thread stores a COPY of by_value; add_to mutates the
    // copy, which is discarded when the thread ends. We join before reading, so
    // there is no race either way.
    std::thread t1([v = by_value]() mutable { add_to(v, 5); });  // v is a copy
    t1.join();
    std::cout << "  after thread with copy:      by_value=" << by_value
              << " (unchanged -- thread saw a copy)\n";

    int by_ref = 100;
    // std::ref(by_ref) wraps a real reference; add_to writes through to ours.
    // join() before we read is the happens-before edge, so no data race.
    std::thread t2(add_to, std::ref(by_ref), 5);
    t2.join();
    std::cout << "  after thread with std::ref:  by_ref=" << by_ref
              << " (updated -- thread shared our variable)\n";
}

// --- Demo 2: returning a result via a captured variable ----------------------
// std::thread can't return; we hand it a slot to write. join() before we read
// establishes happens-before, so the read is safe without extra locking.
void demo_return_result() {
    std::cout << "Demo 2: getting a result out of a worker\n";
    long long result = 0;
    std::thread t([&result] {
        long long s = 0;
        for (int i = 1; i <= 1000; ++i) s += i;
        result = s;  // written before the thread ends...
    });
    t.join();        // ...and join() guarantees we see it here.
    std::cout << "  worker computed sum(1..1000)=" << result << " (read after join)\n";
}

// --- Demo 3: this_thread and sizing a pool -----------------------------------
void demo_this_thread_and_sizing() {
    std::cout << "Demo 3: this_thread + hardware_concurrency\n";
    const unsigned hw = std::thread::hardware_concurrency();
    std::cout << "  hardware_concurrency()=" << hw
              << " (a HINT, may be 0 if unknown; size pools from it, don't trust blindly)\n";

    std::atomic<int> completed{0};
    std::vector<std::thread> pool;         // std::thread is move-only -> emplace
    const unsigned n = hw ? hw : 4u;       // fall back if the hint is 0
    for (unsigned i = 0; i < n; ++i) {
        pool.emplace_back([&completed] {
            std::this_thread::yield();     // hint: let another thread run
            completed.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& t : pool) t.join();
    std::cout << "  launched " << n << " workers (one per hardware thread), "
              << completed.load() << " finished\n";
}

// --- Demo 4: jthread auto-join + cooperative stop_token ----------------------
// std::jthread joins in its destructor, so you cannot "forget". It also gives a
// stop_token: the worker polls stop_requested() and exits cleanly when asked.
void demo_jthread_stop_token() {
    std::cout << "Demo 4: std::jthread auto-join + stop_token\n";
    std::atomic<long long> ticks{0};
    {
        std::jthread worker([&ticks](std::stop_token st) {
            // Loop until someone requests stop. This is COOPERATIVE: nothing
            // force-kills the thread; it chooses to notice and return.
            while (!st.stop_requested()) {
                ticks.fetch_add(1, std::memory_order_relaxed);
                std::this_thread::sleep_for(1ms);
            }
        });
        std::this_thread::sleep_for(20ms);
        worker.request_stop();  // ask it to finish
        // No join() call: ~jthread auto-joins here at end of scope.
    }
    std::cout << "  worker ran " << ticks.load()
              << " ticks then stopped cooperatively; jthread auto-joined\n";
}

// --- Demo 5: the detach hazard, explained (not executed as UB) ---------------
// A detached thread outlives the launching scope. If it captured a reference to
// a local, that local is destroyed while the thread still uses it -> use-after-
// free. We narrate rather than run the UB.
void demo_detach_hazard() {
    std::cout << "Demo 5: why detach is dangerous\n";
    std::cout <<
        "  void f() {\n"
        "    int local = 42;\n"
        "    std::thread([&local]{ /* ...later... */ use(local); }).detach();\n"
        "  }  // f returns, 'local' destroyed; detached thread still reads it -> UAF\n"
        "  Rules: detach only when the thread captures NOTHING by reference to a\n"
        "  shorter-lived scope; prefer jthread/join so lifetimes are explicit.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 2: Threading Basics\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_pass_by_value_vs_ref();
    std::cout << '\n';
    curriculum::demo_return_result();
    std::cout << '\n';
    curriculum::demo_this_thread_and_sizing();
    std::cout << '\n';
    curriculum::demo_jthread_stop_token();
    std::cout << '\n';
    curriculum::demo_detach_hazard();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Thread args are decay-COPIED into the thread; use std::ref for\n"
        "     genuine shared mutable state (and then synchronize it).\n"
        "  2. std::thread returns nothing: write into a captured slot and read it\n"
        "     after join() (join creates the happens-before edge).\n"
        "  3. A joinable thread destroyed without join()/detach() calls\n"
        "     std::terminate(). Every thread must be joined or detached.\n"
        "  4. Prefer std::jthread: it auto-joins and carries a stop_token for\n"
        "     cooperative shutdown. std::thread is move-only (one owner, one join).\n"
        "  5. detach() severs the handle; a detached thread that captured a local\n"
        "     by reference is a use-after-free once that scope exits.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::thread — constructing, joining, detaching and
//   moving threads; hardware_concurrency
//   https://en.cppreference.com/w/cpp/thread/thread
// - cppreference: std::jthread — C++20 auto-joining thread with
//   cooperative cancellation via stop_token
//   https://en.cppreference.com/w/cpp/thread/jthread
// - C++ Core Guidelines CP.25 — prefer std::jthread over std::thread so
//   a thread is a scoped, always-joined resource
//   https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines#cp25-prefer-gsljoining_thread-over-stdthread
// - CppCon 2022, "An Introduction to Multithreading in C++20"
//   (Anthony Williams) — threads, jthread, and synchronization tools
//   https://www.youtube.com/watch?v=A7sVFJLJM-A
// =============================================================================
