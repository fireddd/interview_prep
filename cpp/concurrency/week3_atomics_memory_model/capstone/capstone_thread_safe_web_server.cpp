#include <algorithm>
#include <atomic>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <iostream>
#include <mutex>
#include <optional>
#include <queue>
#include <random>
#include <shared_mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

/*
Capstone (Week 3 - Atomics & the Memory Model):
A Thread-Safe "Web Server" Request Dispatcher
=============================================

This is the integrating project for the week. There are no real sockets -- a
"web server" here is the *concurrency skeleton* underneath one: a queue of
incoming requests, a fixed pool of worker threads that service them, a shared
in-memory cache, and a metrics board. Every hard part of a real server is a
concurrency problem, and this file wires the four primitives from the week into
one correct, deterministic, verifiable program.

The architecture (producer/consumer with a shared store):

    listener thread ---> [ BlockingQueue<Request> ] ---> N worker threads
       (enqueues M                | mutex + condvar |         |   |   |
        requests, then            +-----------------+         v   v   v
        close()s the queue)                             [ Cache: shared_mutex ]
                                                        [ Metrics: atomics    ]

A "request" is a simulated GET or PUT on an integer key. A GET reads the shared
cache; a PUT writes it. That is exactly the read-mostly access pattern of a real
cache tier, so it is the perfect place to show why a *reader/writer* lock beats a
plain mutex.

Each shared datum, its invariant, and the primitive that protects it
-------------------------------------------------------------------
  1. The request queue (std::queue<Request>).
     INVARIANT: FIFO; items are handed to exactly one worker; once `closed_` is
     set no more items are added; a worker only sees "empty AND closed" after it
     has drained everything.
     PRIMITIVE: a std::mutex for the critical section + a std::condition_variable
     so idle workers *block* (sleep) instead of busy-spinning. The wait uses a
     predicate `closed_ || !q_.empty()` -- a predicate lambda re-checked on every
     wakeup, which is the standard cure for "spurious wakeups" (the OS is allowed
     to wake a waiter for no reason) and "lost wakeups".

  2. The cache (std::unordered_map<int,int>).
     INVARIANT: a key maps to the value of the most recent PUT to that key; reads
     never observe a half-written entry.
     PRIMITIVE: a std::shared_mutex. GET takes a std::shared_lock (a "reader"
     lock -- many GETs hold it *simultaneously*), PUT takes a std::unique_lock
     (a "writer" lock -- exclusive, blocks all readers and other writers). For a
     read-mostly cache this lets all the concurrent GETs proceed in parallel and
     only serializes the rare PUT. A plain std::mutex would force GETs to run one
     at a time for no reason.

  3. The metrics (std::atomic<uint64_t> counters).
     INVARIANT: each counter equals the exact number of events of its kind.
     PRIMITIVE: std::atomic with std::memory_order_relaxed. "Relaxed" means the
     hardware guarantees the increment itself is indivisible (no torn/lost count)
     but imposes NO ordering between this counter and any other memory. That is
     precisely right for pure statistics: no other thread's *correctness* depends
     on *when* it observes a counter, so we pay for atomicity and nothing more.
     We read the counters only in main() *after joining every thread*; join is a
     synchronization point (it establishes a happens-before edge), so the reader
     is guaranteed to see the final value of every relaxed increment.

Why this is verifiable (the whole point of a capstone)
------------------------------------------------------
Concurrency bugs hide behind nondeterminism, so we engineer the workload so the
*result* is deterministic even though the *scheduling* is not:
  - The listener generates the request stream from a fixed-seed PRNG, so the same
    multiset of requests is produced every run.
  - Every key is PUT exactly once. Therefore the final value of each key does NOT
    depend on the order PUTs run in -- the final cache is deterministic and we can
    compare it byte-for-byte against a single-threaded reference replay.
  - Order-independent identities must hold regardless of interleaving:
        gets + puts   == total requests processed
        hits + misses == gets            (every GET is a hit xor a miss)
        total processed == requests enqueued
We assert all of these and print a single PASS/FAIL line.

What you will be able to do after this lesson:
    - Build a closable blocking queue with a condition_variable predicate wait.
    - Run a fixed thread pool that shuts down cleanly with no busy-wait and no
      lost items, joining every thread.
    - Choose std::shared_mutex for a read-mostly structure and use shared_lock /
      unique_lock correctly.
    - Justify memory_order_relaxed for metrics and know why reading after join is
      safe.

Interview checkpoints:
    - "How do worker threads know to exit? Show me the shutdown has no race and
       no busy-wait." (closed flag + predicate wait; pop() returns nullopt only
       when empty AND closed.)
    - "Why shared_mutex and not mutex for the cache? When would it be worse?"
    - "Your counters use relaxed ordering -- is the final total correct? Why?"
    - "Where is the happens-before edge that lets main() read the results safely?"
*/


namespace curriculum {

// ---------------------------------------------------------------------------
// The request type: a simulated GET or PUT on an integer key.
// ---------------------------------------------------------------------------
enum class Op { Get, Put };

struct Request {
    Op op;
    int key;
    int value;  // meaningful only for Put
};

// ---------------------------------------------------------------------------
// BlockingQueue: a closable, thread-safe FIFO. This is the "listener socket"
// stand-in -- producers push(), consumers pop(). pop() blocks while the queue
// is empty and open, and returns std::nullopt exactly once the queue is both
// drained AND closed, which is the workers' signal to exit.
// ---------------------------------------------------------------------------
template <class T>
class BlockingQueue {
public:
    void push(T item) {
        {
            std::lock_guard<std::mutex> lk(mu_);
            q_.push(std::move(item));
        }
        // Notify OUTSIDE the lock: the woken worker would immediately block on
        // mu_ if we still held it, so releasing first avoids that hand-off stall.
        cv_.notify_one();
    }

    // Mark the queue closed. After this, once it drains, pop() returns nullopt.
    void close() {
        {
            std::lock_guard<std::mutex> lk(mu_);
            closed_ = true;
        }
        cv_.notify_all();  // wake EVERY blocked worker so they can all exit.
    }

    // Blocks until an item is available or the queue is closed-and-empty.
    // Returns the item, or nullopt to mean "no more items will ever come".
    std::optional<T> pop() {
        std::unique_lock<std::mutex> lk(mu_);
        // Predicate wait: cv_.wait atomically releases mu_ and sleeps; on wakeup
        // it re-acquires mu_ and re-evaluates the predicate. The predicate makes
        // us immune to spurious wakeups (we only proceed when it is really true)
        // and to lost wakeups (if the condition already holds we never sleep).
        cv_.wait(lk, [this] { return closed_ || !q_.empty(); });
        if (q_.empty()) {
            // Only reachable when closed_ is true (predicate) and nothing is left.
            return std::nullopt;
        }
        T item = std::move(q_.front());
        q_.pop();
        return item;
    }

private:
    std::mutex mu_;
    std::condition_variable cv_;
    std::queue<T> q_;
    bool closed_ = false;  // guarded by mu_
};

// ---------------------------------------------------------------------------
// Cache: a read-mostly key/value store behind a shared_mutex.
//   get() -> shared_lock  : concurrent readers run in parallel.
//   put() -> unique_lock  : exclusive writer, blocks readers and other writers.
// ---------------------------------------------------------------------------
class Cache {
public:
    std::optional<int> get(int key) const {
        std::shared_lock<std::shared_mutex> lk(mu_);  // reader lock (shared)
        auto it = map_.find(key);
        if (it == map_.end()) return std::nullopt;
        return it->second;
    }

    void put(int key, int value) {
        std::unique_lock<std::shared_mutex> lk(mu_);  // writer lock (exclusive)
        map_[key] = value;
    }

    // Lock-free read of the underlying map. ONLY sound to call after every
    // thread that touched the cache has been joined (join = happens-before edge),
    // which is exactly when main() verifies the final contents.
    const std::unordered_map<int, int>& contents_after_join() const {
        return map_;
    }

private:
    mutable std::shared_mutex mu_;
    std::unordered_map<int, int> map_;
};

// ---------------------------------------------------------------------------
// Metrics: pure statistics. Every counter is atomic and updated with relaxed
// ordering (justified in this file's top comment). Read only after all joins.
// ---------------------------------------------------------------------------
struct Metrics {
    std::atomic<std::uint64_t> total{0};   // requests fully processed
    std::atomic<std::uint64_t> gets{0};
    std::atomic<std::uint64_t> puts{0};
    std::atomic<std::uint64_t> hits{0};    // GET found the key
    std::atomic<std::uint64_t> misses{0};  // GET did not find the key

    static void bump(std::atomic<std::uint64_t>& c) {
        // relaxed: atomic (no torn count) but no cross-variable ordering needed.
        c.fetch_add(1, std::memory_order_relaxed);
    }
};

// ---------------------------------------------------------------------------
// A single worker: pull requests until the queue is drained-and-closed.
// This is the body each thread in the pool runs.
// ---------------------------------------------------------------------------
void worker_loop(BlockingQueue<Request>& queue, Cache& cache, Metrics& metrics) {
    while (std::optional<Request> req = queue.pop()) {
        const Request& r = *req;
        if (r.op == Op::Get) {
            Metrics::bump(metrics.gets);
            if (cache.get(r.key).has_value()) {
                Metrics::bump(metrics.hits);
            } else {
                Metrics::bump(metrics.misses);
            }
        } else {  // Op::Put
            Metrics::bump(metrics.puts);
            cache.put(r.key, r.value);
        }
        Metrics::bump(metrics.total);
    }
    // pop() returned nullopt: queue closed and empty -> this worker is done.
}

// ---------------------------------------------------------------------------
// Deterministic workload generator. Every key in [0, kKeys) is PUT exactly
// once, so the final cache is order-independent. GETs target [0, 2*kKeys) so
// roughly half of them intentionally miss (keys kKeys..2*kKeys-1 are never PUT).
// The stream is shuffled with a fixed seed: same multiset, same order, every run
// -- but the *scheduling* of who processes what is still up to the OS.
// ---------------------------------------------------------------------------
struct Workload {
    std::vector<Request> requests;               // what the listener enqueues
    std::unordered_map<int, int> expected_cache; // single-threaded reference
    std::uint64_t expected_gets = 0;
    std::uint64_t expected_puts = 0;
};

int value_for_key(int key) {
    // Any deterministic, key-dependent value works; this is just a stand-in for
    // "the payload of the write".
    return key * 7 + 13;
}

Workload build_workload(int keys, int gets, unsigned seed) {
    Workload w;
    std::mt19937 rng(seed);

    // One PUT per key -> deterministic final cache = the reference replay.
    for (int k = 0; k < keys; ++k) {
        w.requests.push_back(Request{Op::Put, k, value_for_key(k)});
        w.expected_cache[k] = value_for_key(k);  // replay the write now.
    }
    w.expected_puts = static_cast<std::uint64_t>(keys);

    // GETs over a wider key range so some are hits and some are misses.
    std::uniform_int_distribution<int> pick(0, 2 * keys - 1);
    for (int i = 0; i < gets; ++i) {
        w.requests.push_back(Request{Op::Get, pick(rng), 0});
    }
    w.expected_gets = static_cast<std::uint64_t>(gets);

    // Deterministic shuffle so PUTs and GETs interleave in the stream.
    std::shuffle(w.requests.begin(), w.requests.end(), rng);
    return w;
}

// ---------------------------------------------------------------------------
// Run the whole server: spin up the pool, run the listener, drain, join, verify.
// Returns true iff every invariant held.
// ---------------------------------------------------------------------------
bool run_server(int num_workers, int keys, int gets, unsigned seed) {
    std::mutex cout_mu;  // guards std::cout (no <syncstream> on this toolchain)
    auto log = [&](const std::string& line) {
        std::lock_guard<std::mutex> lk(cout_mu);
        std::cout << line << '\n';
    };

    Workload work = build_workload(keys, gets, seed);
    const std::uint64_t enqueued = work.requests.size();

    BlockingQueue<Request> queue;
    Cache cache;
    Metrics metrics;

    // Start the fixed thread pool.
    std::vector<std::thread> pool;
    pool.reserve(static_cast<std::size_t>(num_workers));
    for (int i = 0; i < num_workers; ++i) {
        pool.emplace_back(worker_loop, std::ref(queue), std::ref(cache),
                          std::ref(metrics));
    }
    log("  started " + std::to_string(num_workers) + " worker threads");

    // The listener: enqueue every request, then close the queue. Running it on
    // its own thread models a real accept-loop feeding the pool concurrently.
    std::thread listener([&] {
        for (const Request& r : work.requests) queue.push(r);
        queue.close();  // no more requests will ever arrive.
    });

    // Clean shutdown: the listener finishes producing and closes the queue; each
    // worker's pop() then returns nullopt once the queue drains, so the loop
    // exits on its own. We join everyone -- no thread is left running.
    listener.join();
    for (std::thread& t : pool) t.join();
    log("  all threads joined; queue drained and closed");

    // ---- Verification (safe now: every writer thread has been joined) --------
    const std::uint64_t total  = metrics.total.load();
    const std::uint64_t g      = metrics.gets.load();
    const std::uint64_t p      = metrics.puts.load();
    const std::uint64_t hits   = metrics.hits.load();
    const std::uint64_t misses = metrics.misses.load();

    bool ok = true;
    auto check = [&](bool cond, const std::string& name) {
        if (!cond) { ok = false; log("  FAIL: " + name); }
    };

    check(total == enqueued,            "total processed == enqueued");
    check(g + p == total,               "gets + puts == total");
    check(hits + misses == g,           "hits + misses == gets");
    check(g == work.expected_gets,      "gets == expected");
    check(p == work.expected_puts,      "puts == expected");

    // Final cache must byte-for-byte match the single-threaded reference replay.
    const std::unordered_map<int, int>& final_cache = cache.contents_after_join();
    check(final_cache.size() == work.expected_cache.size(),
          "cache size == expected");
    for (const auto& [k, v] : work.expected_cache) {
        auto it = final_cache.find(k);
        check(it != final_cache.end() && it->second == v,
              "cache[" + std::to_string(k) + "] correct");
    }

    // ---- Stats report --------------------------------------------------------
    {
        std::lock_guard<std::mutex> lk(cout_mu);
        std::cout << "\n  ---- stats report ----\n";
        std::cout << "  requests enqueued : " << enqueued << '\n';
        std::cout << "  requests processed: " << total << '\n';
        std::cout << "  gets              : " << g
                  << "  (hits " << hits << ", misses " << misses << ")\n";
        std::cout << "  puts              : " << p << '\n';
        std::cout << "  distinct keys     : " << final_cache.size() << '\n';
    }

    return ok;
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: Thread-Safe Web Server Request Dispatcher\n";
    std::cout << std::string(72, '=') << "\n";
    std::cout << "Simulating: listener -> blocking queue -> thread pool -> "
                 "shared cache\n\n";

    // Run it a few times with different pool sizes. The scheduling differs every
    // run; the verified result must not. All must PASS.
    struct Config { int workers; int keys; int gets; unsigned seed; };
    const Config configs[] = {
        {4,  64, 4000, 12345u},
        {8,  64, 4000, 12345u},   // same workload, more workers -> same result
        {16, 96, 6000, 98765u},
    };

    bool all_pass = true;
    for (const Config& c : configs) {
        std::cout << "Run: workers=" << c.workers << " keys=" << c.keys
                  << " gets=" << c.gets << " seed=" << c.seed << '\n';
        bool pass = curriculum::run_server(c.workers, c.keys, c.gets, c.seed);
        all_pass = all_pass && pass;
        std::cout << "  verification: " << (pass ? "PASS" : "FAIL") << "\n\n";
    }

    std::cout << "OVERALL: " << (all_pass ? "PASS" : "FAIL") << "\n";

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. A server's core is producer/consumer: a listener fills a queue, a\n"
        "     FIXED pool of workers drains it. The pool bounds concurrency and\n"
        "     amortizes thread-creation cost.\n"
        "  2. The blocking queue uses mutex + condition_variable with a PREDICATE\n"
        "     wait (closed_ || !empty). Predicate = immune to spurious and lost\n"
        "     wakeups, and workers sleep instead of busy-spinning.\n"
        "  3. Clean shutdown with no race: close() sets a flag and notify_all()s;\n"
        "     pop() returns nullopt only when the queue is drained AND closed, so\n"
        "     each worker exits its own loop. Then we JOIN every thread.\n"
        "  4. The cache is read-mostly, so it lives behind a std::shared_mutex:\n"
        "     GET = shared_lock (parallel readers), PUT = unique_lock (exclusive).\n"
        "     A plain mutex would needlessly serialize all the concurrent GETs.\n"
        "  5. Metrics are std::atomic incremented with memory_order_relaxed: the\n"
        "     count is atomic (never torn) but carries no ordering obligation,\n"
        "     which is exactly what pure statistics need. Reading them AFTER join\n"
        "     is safe because join is a happens-before edge.\n"
        "  6. Determinism-by-design (one PUT per key, fixed-seed stream) turns a\n"
        "     nondeterministic system into a VERIFIABLE one: gets+puts==total,\n"
        "     hits+misses==gets, and cache == single-threaded reference replay.\n";

    // --- Extension TODOs (core above is complete and verified) ----------------
    // TODO(extend): shard the cache into K sub-maps each with its own
    //               shared_mutex, hashing key % K, to cut writer contention.
    // TODO(extend): add request priorities (a second high-priority queue the
    //               workers check first) and verify starvation bounds.
    // TODO(extend): inject worker failures/retries and assert idempotency of
    //               PUTs under redelivery.
    // TODO(extend): replace the counters report with a latency histogram
    //               (per-request timing) recorded lock-free per worker.

    return all_pass ? 0 : 1;
}
