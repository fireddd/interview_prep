// Solution -- Day 10: Readers-Writers Lock (std::shared_mutex)
// ============================================================
// Complete reference implementation and answer key for exercise_day_10.cpp.
// Standalone: own includes + main. Builds clean, runs, is ThreadSanitizer-clean.
//
//   clang++ -std=c++20 -Wall -Wextra -O2 solution_day_10.cpp -o sol10 -pthread
//   clang++ -std=c++20 -fsanitize=thread -g -O1 solution_day_10.cpp -o sol10t -pthread
//
// The task: a thread-safe key/value Registry where a WRITE (put) is exclusive
// and a READ (get/sum/size) is shared, so many readers run concurrently but a
// writer has the map to itself. The std::map is shared mutable state, so every
// access must be synchronized -- reads with std::shared_lock, writes with
// std::unique_lock, both over one std::shared_mutex.

#include <atomic>
#include <cassert>
#include <cstddef>
#include <cstdio>
#include <map>
#include <mutex>
#include <optional>
#include <shared_mutex>
#include <thread>
#include <vector>

namespace curriculum {

class Registry {
public:
    // WRITER: exclusive. unique_lock keeps out every reader and any other writer
    // while the map's structure is mutated (insert may rebalance/reallocate).
    void put(int key, int value) {
        std::unique_lock<std::shared_mutex> lk(mu_);
        m_[key] = value;
    }

    // READER: shared. Many gets run at once; none may overlap a put.
    std::optional<int> get(int key) const {
        std::shared_lock<std::shared_mutex> lk(mu_);
        auto it = m_.find(key);
        if (it == m_.end()) return std::nullopt;
        return it->second;
    }

    // READER: shared. Consistent snapshot of the total under one lock.
    long sum() const {
        std::shared_lock<std::shared_mutex> lk(mu_);
        long s = 0;
        for (const auto& [k, v] : m_) { (void)k; s += v; }
        return s;
    }

    // READER: shared.
    std::size_t size() const {
        std::shared_lock<std::shared_mutex> lk(mu_);
        return m_.size();
    }

private:
    mutable std::shared_mutex mu_;
    std::map<int, int> m_;
};

}  // namespace curriculum

static void tests() {
    using curriculum::Registry;

    // --- Single-threaded correctness ---
    Registry r;
    r.put(1, 10);
    r.put(2, 20);
    assert(r.get(1) == std::optional<int>(10));
    assert(r.get(2) == std::optional<int>(20));
    assert(r.get(3) == std::nullopt);       // absent key -> nullopt
    assert(r.size() == 2);
    assert(r.sum() == 30);
    r.put(1, 15);                            // update, not insert
    assert(r.get(1) == std::optional<int>(15));
    assert(r.size() == 2);
    assert(r.sum() == 35);

    // --- Concurrent writers (distinct key ranges) + concurrent readers ---
    // Writers share one Registry, so map mutations MUST be under unique_lock or
    // the std::map corrupts. Readers hammer the shared path concurrently.
    Registry big;
    constexpr int W = 4;      // writers
    constexpr int K = 500;    // keys per writer
    std::atomic<bool> stop{false};

    std::vector<std::thread> writers;
    for (int w = 0; w < W; ++w) {
        writers.emplace_back([&big, w] {
            for (int i = 0; i < K; ++i) {
                int key = w * K + i;
                big.put(key, key + 1);        // value = key + 1
            }
        });
    }
    std::vector<std::thread> readers;
    for (int rr = 0; rr < 4; ++rr) {
        readers.emplace_back([&big, &stop] {
            while (!stop.load()) {
                (void)big.sum();
                (void)big.get(0);
                (void)big.size();
            }
        });
    }
    for (auto& t : writers) t.join();
    stop.store(true);
    for (auto& t : readers) t.join();

    // Every key 0..W*K-1 present once, value = key+1.
    const std::size_t expected_size = static_cast<std::size_t>(W) * K;
    const long n = static_cast<long>(W) * K;
    const long expected_sum = n * (n + 1) / 2;   // sum of (key+1) for key in [0,n)
    assert(big.size() == expected_size);
    assert(big.sum() == expected_sum);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
