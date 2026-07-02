#include <atomic>
#include <cstdint>
#include <iostream>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

/*
Capstone -- Week 5: A Parallel Map-Reduce Data Processor
========================================================

This capstone ties the week together into one working parallel pipeline, the
same shape as a real batch job (think a mini word-count over a shard of logs):

    input records --> [MAP in parallel] --> [SHUFFLE by key] --> [REDUCE per key]

  - MAP runs across a fixed pool of worker threads, each processing a disjoint
    CHUNK of the input (static partitioning -- no shared state, so no locks on
    the hot path). Each worker emits (key, count) pairs into its OWN local map.
  - SHUFFLE/COMBINE merges the workers' local maps into the global result. Doing
    the merge once per worker (not once per record) keeps the only lock cold.
  - REDUCE here is summation, already folded into the per-key counts.

The whole point of the pattern: threads share nothing while doing the expensive
work, and synchronize only at the cheap combine step. We prove correctness by
checking the parallel result against a plain single-threaded computation over the
same data -- they must match exactly.

Extend it: add a dynamic work queue (work-stealing) instead of static chunks,
spill large groups to disk, or parallelize the combine as a tree reduction.
*/


namespace curriculum {

using Key = int;
using LocalMap = std::unordered_map<Key, std::int64_t>;

// Deterministic synthetic dataset so the run is reproducible (no RNG).
std::vector<Key> make_dataset(int n, int key_space) {
    std::vector<Key> data;
    data.reserve(n);
    for (int i = 0; i < n; ++i) {
        // A mix so counts are uneven across keys, like real data.
        data.push_back((i * 2654435761u >> 13) % key_space);
    }
    return data;
}

// MAP+combine: partition the data into `workers` contiguous chunks, count keys
// in each chunk with NO shared state, then merge the per-worker maps once.
LocalMap parallel_count(const std::vector<Key>& data, int workers) {
    const std::size_t n = data.size();
    std::vector<LocalMap> partials(workers);

    std::vector<std::thread> pool;
    for (int w = 0; w < workers; ++w) {
        // Static partition: worker w owns [begin, end). Disjoint -> lock-free.
        const std::size_t begin = n * w / workers;
        const std::size_t end   = n * (w + 1) / workers;
        pool.emplace_back([&data, &partials, w, begin, end] {
            LocalMap& local = partials[w];
            for (std::size_t i = begin; i < end; ++i) ++local[data[i]];
        });
    }
    for (auto& t : pool) t.join();

    // SHUFFLE/COMBINE: fold the partials into one result (cheap, single-threaded).
    LocalMap result;
    for (const LocalMap& p : partials)
        for (const auto& [key, cnt] : p) result[key] += cnt;
    return result;
}

// The oracle: the obvious single-threaded computation, used to verify.
LocalMap serial_count(const std::vector<Key>& data) {
    LocalMap result;
    for (Key k : data) ++result[k];
    return result;
}

void run() {
    constexpr int kRecords = 4'000'000;
    constexpr int kKeySpace = 1000;
    const unsigned hw = std::thread::hardware_concurrency();
    const int workers = static_cast<int>(hw ? hw : 4);

    std::cout << "Dataset: " << kRecords << " records over " << kKeySpace
              << " keys; mapping across " << workers << " worker threads\n";

    const std::vector<Key> data = make_dataset(kRecords, kKeySpace);

    LocalMap par = parallel_count(data, workers);
    LocalMap ser = serial_count(data);

    // Verify: same number of distinct keys, same count for every key, same total.
    std::int64_t par_total = 0, ser_total = 0;
    for (auto& [k, v] : par) par_total += v;
    for (auto& [k, v] : ser) ser_total += v;

    bool match = (par.size() == ser.size()) && (par_total == ser_total);
    if (match)
        for (const auto& [k, v] : ser)
            if (par[k] != v) { match = false; break; }

    std::cout << "  parallel: " << par.size() << " keys, total=" << par_total << '\n';
    std::cout << "  serial:   " << ser.size() << " keys, total=" << ser_total << '\n';
    std::cout << "  result -> "
              << (match && par_total == kRecords
                      ? "OK: parallel map-reduce matches the serial oracle exactly\n"
                      : "MISMATCH\n");
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone -- Week 5: A Parallel Map-Reduce Data Processor\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::run();

    std::cout << "\nWHAT THIS DEMONSTRATED\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Static partitioning: each worker owns a disjoint chunk, so the\n"
        "     expensive map phase needs no locks at all.\n"
        "  2. Combine once per worker, not once per record -- the only shared step\n"
        "     stays cold, so it doesn't become the bottleneck.\n"
        "  3. Always verify a parallel result against a simple serial oracle:\n"
        "     same keys, same per-key counts, same total.\n";
    return 0;
}
