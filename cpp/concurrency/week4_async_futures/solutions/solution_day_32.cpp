#include <atomic>
#include <cassert>
#include <cstdio>
#include <future>
#include <stdexcept>
#include <thread>
#include <vector>

/*
Solution -- Day 32: Packaged Tasks and gather / when_all
========================================================

Reference implementation of the fan-in helpers. gather waits on each future in
input order and returns results positionally, so result[i] == futures[i].get();
any task exception propagates via .get() (all-or-throw). when_all just waits.
This file is standalone: compile and run it to see "All tests passed."
*/

namespace curriculum {

// Wait on each future in order; return results in input order. .get() rethrows a
// task's stored exception, which then propagates out of gather (all-or-throw).
template <class T>
std::vector<T> gather(std::vector<std::future<T>> futures) {
    std::vector<T> results;
    results.reserve(futures.size());
    for (auto& f : futures) {
        results.push_back(f.get());  // blocks until this specific task is done
    }
    return results;
}

// Wait until every void future is ready. .get() supplies the happens-before edge
// and surfaces any stored exception; no results are kept.
void when_all(std::vector<std::future<void>> futures) {
    for (auto& f : futures) {
        f.get();
    }
}

}  // namespace curriculum

// --- Test harness (identical to the exercise) --------------------------------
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
