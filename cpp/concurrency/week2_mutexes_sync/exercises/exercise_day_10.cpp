// Exercise -- Day 10: Readers-Writers Lock (std::shared_mutex)
// ============================================================
// Fill in the TODO(you) bodies in class Registry so tests() passes. Do not edit
// tests() or main(). With the stubs as shipped, tests() FAILS at an assertion --
// that is expected. Make it print "All tests passed."
//
//   clang++ -std=c++20 -Wall -Wextra -O2 exercise_day_10.cpp -o ex10 -pthread
//   ./ex10        # fails on an assert until you implement the stubs
//
// Reference answer: solutions/solution_day_10.cpp (open it only after trying).
//
// TASK
//   Implement a thread-safe key/value Registry backed by std::map<int,int>.
//   The map is shared mutable state, so EVERY access must be synchronized:
//     - reads  (get, sum, size)  take a std::shared_lock  (many at once)
//     - writes (put)             take a std::unique_lock  (exclusive)
//   Both lock a single std::shared_mutex. Prefer RAII lock guards.
//
// QUIZ (answer before you code)
//   Q1: Which lock type does a reader take, which does a writer take, and what
//       is the invariant between them?
//   A1: Reader = std::shared_lock (shared ownership, many concurrent). Writer =
//       std::unique_lock (exclusive). Invariant: while any unique_lock is held,
//       zero shared_locks are held, and vice versa.
//
//   Q2: You only read one int in get(). Is std::shared_mutex always faster than
//       a plain std::mutex here?
//   A2: No. A shared_lock still does atomic reader-count bookkeeping. For a tiny
//       critical section it can cost MORE than a plain mutex; the win needs
//       frequent, genuinely concurrent, non-trivial reads.
//
//   Q3: You store bid and ask as two independent atomics instead of locking.
//       What can a reader observe, and why does a single lock fix it?
//   A3: A torn snapshot -- the new bid with the old ask (ask <= bid). Per-field
//       atomicity is not snapshot atomicity; one lock makes the two updates a
//       single atomic step to any reader.
//
//   Q4: For a market-data snapshot read by many threads and written by one, is
//       reader-preference or writer-preference better, and why?
//   A4: Writer-preference: it blocks new readers once a writer is queued, so the
//       published snapshot stays fresh instead of starving the writer.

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
    // WRITER: exclusive. Insert or update m_[key] = value.
    void put(int key, int value) {
        // TODO(you): take a std::unique_lock<std::shared_mutex> on mu_, then
        //            m_[key] = value;  (Stub does nothing -> tests fail.)
        (void)key;
        (void)value;
    }

    // READER: shared. Return the value for key, or std::nullopt if absent.
    std::optional<int> get(int key) const {
        // TODO(you): take a std::shared_lock<std::shared_mutex> on mu_, look up
        //            key in m_, return its value or std::nullopt.
        (void)key;
        return std::nullopt;                 // wrong sentinel until implemented
    }

    // READER: shared. Return the sum of all stored values.
    long sum() const {
        // TODO(you): shared_lock, then sum every value in m_.
        return -1;                           // wrong sentinel until implemented
    }

    // READER: shared. Return the number of stored keys.
    std::size_t size() const {
        // TODO(you): shared_lock, then return m_.size().
        return 0;                            // wrong sentinel until implemented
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
