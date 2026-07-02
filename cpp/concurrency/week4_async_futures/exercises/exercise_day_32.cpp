#include <atomic>
#include <cassert>
#include <cstdio>
#include <future>
#include <stdexcept>
#include <thread>
#include <vector>

/*
Exercise -- Day 32: Packaged Tasks and gather / when_all
========================================================

Problem:
    Implement the fan-in helpers taught today. You are given vectors of futures
    produced by std::packaged_tasks running on worker threads; combine them.

    1. gather<T>(vector<future<T>>) -> vector<T>
         Wait on every future and return a vector of results in the SAME order
         as the input futures (result[i] == futures[i].get()). If any future
         holds an exception, let it propagate out of gather (all-or-throw).

    2. when_all(vector<future<void>>) -> void
         Wait until every future is ready. No results to return; just make sure
         all tasks have completed (and let any exception propagate).

    Fill in the TODO(you) bodies. Do not change the tests. main() will abort on
    a failed assert until your implementations are correct.

Quiz:
Q1: Why is std::packaged_task move-only, not copyable?
A1: It owns the wrapped callable and the single shared result state (the promise
    side of one future). Copying would create two owners of one result mailbox,
    which makes no sense; so it is move-only and you std::move it onto a thread.

Q2: In gather, why does calling .get() in input order preserve result order even
    though tasks finish in arbitrary order?
A2: We index results by position. .get() on future i blocks until task i is done
    and returns exactly task i's value, so result[i] always maps to task i
    regardless of which task finished first.

Q3: A task in your gather throws. What does the caller see, and why?
A3: The exception is stored in that task's future and re-thrown by .get(). gather
    does not catch it, so it propagates to the caller: all-or-throw, never a
    partially filled vector.

Q4: When would you prefer a std::latch (Day 33) over collecting futures here?
A4: When you only need "all N finished" with no per-task result and no exception
    plumbing -- a latch is a single atomic counter, cheaper than N future states.
*/

namespace curriculum {

// TODO(you): wait on each future in order and return the results in input order.
// Requirements:
//   - results[i] must equal futures[i].get()
//   - if a future holds an exception, let it propagate (do NOT catch it)
// Replace this wrong stub (returns an empty vector, ignoring the futures).
template <class T>
std::vector<T> gather(std::vector<std::future<T>> futures) {
    (void)futures;
    return {};  // WRONG: drops every result. Implement the ordered fan-in.
}

// TODO(you): wait until every void future is ready, then return.
// Let any exception stored in a future propagate. Replace this wrong stub.
void when_all(std::vector<std::future<void>> futures) {
    (void)futures;
    throw std::logic_error("when_all not implemented");  // WRONG: implement me.
}

}  // namespace curriculum

// --- Test harness (do not edit) ---------------------------------------------
// Helper: spawn N packaged_tasks on threads, return their futures. Each task i
// computes fn(i). Threads are joined before returning so tests are deterministic.
template <class F>
static std::vector<std::future<int>> spawn_int_tasks(int n, F fn) {
    std::vector<std::future<int>> futures;
    std::vector<std::thread> workers;
    for (int i = 0; i < n; ++i) {
        std::packaged_task<int(int)> task(fn);
        futures.push_back(task.get_future());
        workers.emplace_back(std::move(task), i);
    }
    for (auto& w : workers) w.join();
    return futures;
}

static void tests() {
    // gather preserves order and values: task i returns i*10.
    {
        auto futures = spawn_int_tasks(5, [](int i) { return i * 10; });
        std::vector<int> got = curriculum::gather(std::move(futures));
        assert(got.size() == 5);
        for (int i = 0; i < 5; ++i) assert(got[i] == i * 10);
    }

    // packaged_task delivers a single result through its future, via gather.
    {
        std::packaged_task<int(int)> task([](int x) { return x + 100; });
        std::future<int> f = task.get_future();
        std::thread worker(std::move(task), 7);
        std::vector<std::future<int>> one;
        one.push_back(std::move(f));
        std::vector<int> got = curriculum::gather(std::move(one));
        worker.join();
        assert(got.size() == 1 && got[0] == 107);
    }

    // gather is all-or-throw: task 2 throws, gather must propagate.
    {
        auto futures = spawn_int_tasks(4, [](int i) -> int {
            if (i == 2) throw std::runtime_error("boom");
            return i;
        });
        bool threw = false;
        try {
            (void)curriculum::gather(std::move(futures));
        } catch (const std::runtime_error&) {
            threw = true;
        }
        assert(threw);
    }

    // when_all waits for all void tasks (a shared counter reaches N).
    {
        std::atomic<int> ran{0};
        std::vector<std::future<void>> futures;
        std::vector<std::thread> workers;
        for (int i = 0; i < 6; ++i) {
            std::packaged_task<void()> task([&ran] {
                ran.fetch_add(1, std::memory_order_relaxed);
            });
            futures.push_back(task.get_future());
            workers.emplace_back(std::move(task));
        }
        curriculum::when_all(std::move(futures));
        for (auto& w : workers) w.join();
        assert(ran.load() == 6);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
