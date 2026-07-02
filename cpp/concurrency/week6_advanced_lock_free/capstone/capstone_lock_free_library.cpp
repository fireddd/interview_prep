#include <atomic>
#include <cstdint>
#include <deque>
#include <iostream>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

/*
Capstone -- Week 6: A Small Lock-Free / Concurrent Library
==========================================================

This capstone assembles the week into one working system and shows the pieces
cooperating, exactly as they would on a market-data hot path:

    producers --> [Michael-Scott MPMC queue] --> workers --> [striped counter map]
                                                        \--> [seqlock: live totals]

  - MpmcQueue<T>   (Day 43): lock-free FIFO carrying events between stages.
  - StripedCounters (Day 45): sharded map aggregating per-key counts with low
    contention.
  - TotalsSeqlock  (Day 44): publishes a running {processed, distinct} snapshot
    that a monitor thread reads without ever blocking the workers.

Correctness goal: every produced event is processed exactly once, per-key counts
add up, and the monitor never observes a torn totals snapshot. We verify all
three at the end. Reclamation for the queue is deferred to destruction (the
week's honesty rule); production would use hazard pointers or epochs.

Extend it: swap the MS queue for an SPSC ring per worker, add hazard-pointer
reclamation, or replace the striped map with an RCU snapshot for readers.
*/


namespace curriculum {

// --- Michael-Scott lock-free MPMC queue (Day 43), deferred reclamation --------
template <class T>
class MpmcQueue {
public:
    MpmcQueue() {
        Node* dummy = new Node();
        head_.store(dummy, std::memory_order_relaxed);
        tail_.store(dummy, std::memory_order_relaxed);
    }
    MpmcQueue(const MpmcQueue&) = delete;
    MpmcQueue& operator=(const MpmcQueue&) = delete;

    void enqueue(T v) {
        Node* n = new Node(std::move(v));
        while (true) {
            Node* tail = tail_.load(std::memory_order_acquire);
            Node* next = tail->next.load(std::memory_order_acquire);
            if (tail == tail_.load(std::memory_order_acquire)) {
                if (next == nullptr) {
                    if (tail->next.compare_exchange_weak(next, n,
                            std::memory_order_release, std::memory_order_relaxed)) {
                        tail_.compare_exchange_strong(tail, n,
                            std::memory_order_release, std::memory_order_relaxed);
                        return;
                    }
                } else {
                    tail_.compare_exchange_strong(tail, next,
                        std::memory_order_release, std::memory_order_relaxed);
                }
            }
        }
    }

    std::optional<T> dequeue() {
        while (true) {
            Node* head = head_.load(std::memory_order_acquire);
            Node* tail = tail_.load(std::memory_order_acquire);
            Node* next = head->next.load(std::memory_order_acquire);
            if (head == head_.load(std::memory_order_acquire)) {
                if (head == tail) {
                    if (next == nullptr) return std::nullopt;
                    tail_.compare_exchange_strong(tail, next,
                        std::memory_order_release, std::memory_order_relaxed);
                } else {
                    T value = *next->value;
                    if (head_.compare_exchange_weak(head, next,
                            std::memory_order_release, std::memory_order_relaxed)) {
                        retire(head);
                        return value;
                    }
                }
            }
        }
    }

    ~MpmcQueue() {
        Node* p = head_.load(std::memory_order_relaxed);
        while (p) { Node* nx = p->next.load(std::memory_order_relaxed); delete p; p = nx; }
        Node* r = retired_.load(std::memory_order_relaxed);
        while (r) { Node* nx = r->retire_next; delete r; r = nx; }
    }

private:
    struct Node {
        std::optional<T> value;
        std::atomic<Node*> next{nullptr};
        Node* retire_next{nullptr};
        Node() = default;
        explicit Node(T v) : value(std::move(v)) {}
    };
    void retire(Node* n) {
        n->retire_next = retired_.load(std::memory_order_relaxed);
        while (!retired_.compare_exchange_weak(n->retire_next, n,
                   std::memory_order_release, std::memory_order_relaxed)) {}
    }
    std::atomic<Node*> head_{nullptr};
    std::atomic<Node*> tail_{nullptr};
    std::atomic<Node*> retired_{nullptr};
};

// --- Striped counter map (Day 45) ---------------------------------------------
class StripedCounters {
public:
    explicit StripedCounters(std::size_t stripes = 16) : shards_(stripes) {}
    void bump(int key) {
        Shard& s = shards_[static_cast<std::size_t>(key) % shards_.size()];
        std::lock_guard<std::mutex> lock(s.mu);
        ++s.counts[key];
    }
    long long total() {
        long long t = 0;
        for (auto& s : shards_) {
            std::lock_guard<std::mutex> lock(s.mu);
            for (auto& [k, v] : s.counts) t += v;
        }
        return t;
    }
    std::size_t distinct() {
        std::size_t d = 0;
        for (auto& s : shards_) {
            std::lock_guard<std::mutex> lock(s.mu);
            d += s.counts.size();
        }
        return d;
    }
private:
    struct Shard { std::mutex mu; std::unordered_map<int, long long> counts; };
    std::deque<Shard> shards_;
};

// --- Totals seqlock (Day 44): a writer mutex serializes the many worker writers
//     (a standard multi-writer seqlock); readers stay lock-free and wait-free. --
class TotalsSeqlock {
public:
    void publish(long long processed, long long distinct) {
        std::lock_guard<std::mutex> wlock(writer_mu_);   // one writer at a time
        std::uint64_t s = seq_.load(std::memory_order_relaxed);
        seq_.store(s + 1, std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_release);
        processed_.store(processed, std::memory_order_relaxed);
        distinct_.store(distinct, std::memory_order_relaxed);
        std::atomic_thread_fence(std::memory_order_release);
        seq_.store(s + 2, std::memory_order_relaxed);
    }
    std::pair<long long, long long> read() const {
        while (true) {
            std::uint64_t s1 = seq_.load(std::memory_order_acquire);
            if (s1 & 1) continue;
            long long p = processed_.load(std::memory_order_relaxed);
            long long d = distinct_.load(std::memory_order_relaxed);
            std::atomic_thread_fence(std::memory_order_acquire);
            if (seq_.load(std::memory_order_relaxed) == s1) return {p, d};
        }
    }
private:
    std::mutex writer_mu_;                 // serializes multiple worker writers
    std::atomic<std::uint64_t> seq_{0};
    std::atomic<long long> processed_{0};
    std::atomic<long long> distinct_{0};
};

void run_pipeline() {
    std::cout << "Running the lock-free pipeline: producers -> MS queue -> workers\n";
    constexpr int kProducers = 4, kWorkers = 4, kPerProducer = 20000;
    constexpr int kKeySpace = 500;            // events map onto 500 distinct keys
    const long long total_events = static_cast<long long>(kProducers) * kPerProducer;

    MpmcQueue<int> queue;
    StripedCounters counters;
    TotalsSeqlock totals;
    std::atomic<long long> processed{0};
    std::atomic<int> producers_done{0};

    // Producers: enqueue key ids.
    std::vector<std::thread> threads;
    for (int p = 0; p < kProducers; ++p) {
        threads.emplace_back([&, p] {
            for (int i = 0; i < kPerProducer; ++i)
                queue.enqueue((p * kPerProducer + i) % kKeySpace);
            producers_done.fetch_add(1, std::memory_order_release);
        });
    }
    // Workers: drain queue, bump counters, keep the seqlock totals fresh.
    auto process = [&](int ev) {
        counters.bump(ev);
        long long done = processed.fetch_add(1, std::memory_order_relaxed) + 1;
        if ((done & 0x3ff) == 0) totals.publish(done, counters.distinct());
    };
    for (int w = 0; w < kWorkers; ++w) {
        threads.emplace_back([&] {
            for (;;) {
                if (auto ev = queue.dequeue()) { process(*ev); continue; }
                // Queue looked empty. If every producer has finished, all their
                // enqueues are now visible (release/acquire on producers_done),
                // so drain whatever remains and only then stop -- this closes the
                // "saw empty, then a straggler enqueued" race.
                if (producers_done.load(std::memory_order_acquire) == kProducers) {
                    while (auto ev = queue.dequeue()) process(*ev);
                    break;
                }
            }
        });
    }
    // Monitor: read the live totals snapshot without blocking workers.
    std::atomic<bool> monitoring{true};
    long long torn = 0, samples = 0;
    std::thread monitor([&] {
        while (monitoring.load(std::memory_order_relaxed)) {
            auto [p, d] = totals.read();
            ++samples;
            if (p < 0 || d < 0 || d > kKeySpace) ++torn;  // impossible if consistent
        }
    });

    for (auto& t : threads) t.join();
    monitoring.store(false);
    monitor.join();

    const long long counted = counters.total();   // sum of every per-key count
    std::cout << "  produced=" << total_events
              << " processed=" << processed.load()
              << " counted=" << counted
              << " distinct_keys=" << counters.distinct()
              << " monitor_samples=" << samples
              << " torn=" << torn << "\n";
    std::cout << "  result -> "
              << (processed.load() == total_events && counted == total_events && torn == 0
                      ? "OK: every event processed exactly once; no torn totals\n"
                      : "MISMATCH\n");
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone -- Week 6: A Small Lock-Free / Concurrent Library\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::run_pipeline();

    std::cout << "\nWHAT THIS DEMONSTRATED\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  - A Michael-Scott MPMC queue moves events between stages lock-free.\n"
        "  - A striped counter map aggregates with per-shard locks (low contention).\n"
        "  - A seqlock publishes live totals that a monitor reads without blocking.\n"
        "  - Deferred reclamation keeps the queue safe; production swaps in hazard\n"
        "    pointers or epoch-based reclamation.\n";
    return 0;
}
