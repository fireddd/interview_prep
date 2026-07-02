#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <deque>
#include <future>
#include <iostream>
#include <latch>
#include <map>
#include <mutex>
#include <numeric>
#include <optional>
#include <queue>
#include <random>
#include <semaphore>
#include <shared_mutex>
#include <sstream>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

using namespace std::chrono_literals;

/*
Exercise - Day 1: Concurrency Fundamentals
==========================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: What should every shared-state C++ exercise identify first?
A1: the invariant and the synchronization primitive that protects it

Q2: What is a data race in C++?
A2: two conflicting unsynchronized accesses where at least one is a write; behavior is undefined

Q3: Why use RAII locks?
A3: to release locks reliably on every exit path, including exceptions

*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

void demo_thread() {
    std::cout << "Demo: true std::thread parallelism and shared process memory\n";
    std::vector<std::thread> threads;
    std::mutex out_mu;
    for (int i = 0; i < 4; ++i) {
        threads.emplace_back([i, &out_mu] {
            auto id = std::this_thread::get_id();
            std::lock_guard<std::mutex> lock(out_mu);
            std::cout << "  worker " << i << " ran on std::thread id " << id << '\n';
        });
    }
    for (auto& t : threads) t.join();
}

void demo_mutex() {
    std::cout << "Demo: protecting a shared counter with std::mutex\n";
    int counter = 0;
    std::mutex mu;
    std::vector<std::thread> threads;
    for (int i = 0; i < 4; ++i) {
        threads.emplace_back([&] {
            for (int n = 0; n < 10000; ++n) {
                std::lock_guard<std::mutex> lock(mu);
                ++counter;
            }
        });
    }
    for (auto& t : threads) t.join();
    std::cout << "  expected=40000 actual=" << counter << '\n';
}

void demo_condition() {
    std::cout << "Demo: condition_variable with a predicate wait\n";
    std::mutex mu;
    std::condition_variable cv;
    std::queue<int> q;
    bool done = false;
    std::thread producer([&] {
        for (int i = 1; i <= 5; ++i) {
            {
                std::lock_guard<std::mutex> lock(mu);
                q.push(i);
            }
            cv.notify_one();
        }
        {
            std::lock_guard<std::mutex> lock(mu);
            done = true;
        }
        cv.notify_all();
    });
    std::thread consumer([&] {
        int sum = 0;
        std::unique_lock<std::mutex> lock(mu);
        cv.wait(lock, [&] { return done || !q.empty(); });
        while (!q.empty()) {
            sum += q.front();
            q.pop();
        }
        std::cout << "  consumed sum=" << sum << '\n';
    });
    producer.join();
    consumer.join();
}

void demo_semaphore() {
    std::cout << "Demo: counting_semaphore bounds concurrent access\n";
    std::counting_semaphore<2> permits(2);
    std::atomic<int> inside{0};
    std::atomic<int> max_inside{0};
    std::vector<std::thread> threads;
    for (int i = 0; i < 6; ++i) {
        threads.emplace_back([&] {
            permits.acquire();
            int now = ++inside;
            max_inside.store(std::max(max_inside.load(), now));
            std::this_thread::sleep_for(5ms);
            --inside;
            permits.release();
        });
    }
    for (auto& t : threads) t.join();
    std::cout << "  max simultaneous holders=" << max_inside.load() << '\n';
}

void demo_queue() {
    std::cout << "Demo: blocking queue style producer-consumer\n";
    std::mutex mu;
    std::condition_variable cv;
    std::deque<int> q;
    bool closed = false;
    std::thread producer([&] {
        for (int i = 0; i < 10; ++i) {
            {
                std::lock_guard<std::mutex> lock(mu);
                q.push_back(i);
            }
            cv.notify_one();
        }
        {
            std::lock_guard<std::mutex> lock(mu);
            closed = true;
        }
        cv.notify_all();
    });
    std::thread consumer([&] {
        int count = 0;
        while (true) {
            std::unique_lock<std::mutex> lock(mu);
            cv.wait(lock, [&] { return closed || !q.empty(); });
            if (q.empty() && closed) break;
            q.pop_front();
            ++count;
        }
        std::cout << "  consumed items=" << count << '\n';
    });
    producer.join();
    consumer.join();
}

void demo_shared_mutex() {
    std::cout << "Demo: shared_mutex allows concurrent readers and exclusive writers\n";
    std::map<std::string, int> cache{{"a", 1}};
    std::shared_mutex mu;
    auto reader = [&] {
        std::shared_lock<std::shared_mutex> lock(mu);
        return cache.at("a");
    };
    auto writer = [&] {
        std::unique_lock<std::shared_mutex> lock(mu);
        cache["a"] += 1;
    };
    std::thread t1(reader), t2(reader), t3(writer);
    t1.join(); t2.join(); t3.join();
    std::cout << "  final value=" << cache["a"] << '\n';
}

void demo_deadlock() {
    std::cout << "Demo: std::scoped_lock acquires multiple mutexes safely\n";
    std::mutex left, right;
    int protected_value = 0;
    auto worker = [&] {
        for (int i = 0; i < 1000; ++i) {
            std::scoped_lock lock(left, right);
            ++protected_value;
        }
    };
    std::thread a(worker), b(worker);
    a.join(); b.join();
    std::cout << "  no deadlock; value=" << protected_value << '\n';
}

void demo_atomic() {
    std::cout << "Demo: atomic fetch_add and compare_exchange retry loop\n";
    std::atomic<int> counter{0};
    std::vector<std::thread> threads;
    for (int i = 0; i < 4; ++i) {
        threads.emplace_back([&] {
            for (int n = 0; n < 10000; ++n) counter.fetch_add(1, std::memory_order_relaxed);
        });
    }
    for (auto& t : threads) t.join();
    int expected = counter.load();
    int desired;
    do {
        desired = expected + 1;
    } while (!counter.compare_exchange_weak(expected, desired));
    std::cout << "  after CAS increment=" << counter.load() << '\n';
}

void demo_future() {
    std::cout << "Demo: std::async fan-out/fan-in\n";
    std::vector<std::future<int>> futures;
    for (int i = 1; i <= 4; ++i) {
        futures.push_back(std::async(std::launch::async, [i] { return i * i; }));
    }
    int total = 0;
    for (auto& f : futures) total += f.get();
    std::cout << "  sum of squares=" << total << '\n';
}

void demo_once() {
    std::cout << "Demo: std::call_once initializes shared state exactly once\n";
    std::once_flag flag;
    int initialized = 0;
    auto init = [&] { initialized += 1; };
    std::thread a([&] { std::call_once(flag, init); });
    std::thread b([&] { std::call_once(flag, init); });
    a.join(); b.join();
    std::cout << "  initialization count=" << initialized << '\n';
}

void demo_distributed() {
    std::cout << "Demo: in-memory distributed-system simulation\n";
    struct Node { int id; bool alive = true; std::unordered_map<std::string, int> data; };
    std::vector<Node> nodes{{1}, {2}, {3}};
    auto quorum = [&] {
        return static_cast<int>(std::count_if(nodes.begin(), nodes.end(), [](const Node& n) { return n.alive; })) > static_cast<int>(nodes.size() / 2);
    };
    std::unordered_set<std::string> seen_requests;
    auto idempotent_set = [&](const std::string& request_id, const std::string& key, int value) {
        if (!quorum()) return false;
        if (!seen_requests.insert(request_id).second) return true;
        for (auto& node : nodes) if (node.alive) node.data[key] = value;
        return true;
    };
    bool first = idempotent_set("req-1", "balance", 100);
    bool duplicate = idempotent_set("req-1", "balance", 200);
    nodes[2].alive = false;
    std::cout << "  quorum=" << quorum() << " first=" << first << " duplicate=" << duplicate
              << " value=" << nodes[0].data["balance"] << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 1: Concurrency Fundamentals\n";
    std::cout << "  - Re-implement the demo using the primitive named by the lesson.\n";
    std::cout << "  - Add one stress test with at least 4 worker threads.\n";
    std::cout << "  - Add one failure experiment: remove the synchronization and describe the bug.\n";
}

void solution_demo() {
    curriculum::print_topics({
        "concurrency vs parallelism",
        "processes vs threads",
        "context switching",
        "race conditions",
        "critical sections",
        "Coffman deadlock conditions",
        "C++ has true CPU parallelism for std::thread unlike CPython's GIL-bound bytecode execution"
    });
    curriculum::demo_thread();
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
