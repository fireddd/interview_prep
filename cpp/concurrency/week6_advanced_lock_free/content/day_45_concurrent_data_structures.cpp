#include <atomic>
#include <deque>
#include <functional>
#include <iostream>
#include <mutex>
#include <optional>
#include <shared_mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>

/*
Day 45: Concurrent Data Structures -- Striped Locks and RCU
===========================================================

Fully lock-free structures (Days 42-44) are powerful but hard and often not
worth it. Most real concurrent containers use one of two pragmatic designs that
interviews expect you to reach for BEFORE hand-rolling CAS:

1) LOCK STRIPING (sharding). A single mutex around a whole hash map serializes
   every operation -- one big bottleneck. Instead, split the map into S
   independent shards, each with its OWN mutex. A key hashes to a shard; two
   threads touching different shards never contend. This is how Java's old
   ConcurrentHashMap and countless C++ market-data caches scale: near-linear
   throughput up to S concurrent operations, for the price of S locks.

   Watch out for FALSE SHARING: if the S mutexes sit in one array packed onto a
   few cache lines, two threads locking different stripes still ping-pong the
   same cache line. Pad them (Day 39) if the profile says so.

2) RCU / COPY-ON-WRITE for READ-MOSTLY data. When reads vastly outnumber writes
   (a config, a routing table), make readers pay NOTHING: publish the data
   behind a single atomic pointer. A reader does one acquire-load and reads an
   immutable snapshot -- no lock, no CAS. A writer builds a whole new version and
   atomically swaps the pointer (copy-on-write). The catch is reclamation: you
   can't free the old version until every reader that grabbed it is done. That
   "wait for readers to leave" step is the grace period at the heart of RCU. We
   defer frees to destruction here to keep it safe and simple.

What you will be able to do after this lesson:
    - Build a striped/sharded concurrent map and say why it scales.
    - Explain where false sharing can sneak back into the stripe array.
    - Build a read-mostly structure with atomic-pointer publication (RCU/COW).
    - Explain the grace-period / reclamation problem for RCU.

Interview checkpoints:
    - "Design a concurrent hash map for a market-data cache: striped vs fully
       lock-free. When is blocking actually the right call?"
    - "Explain RCU. Why are readers effectively zero-cost, and when can a stale
       copy be reclaimed?"
*/


namespace curriculum {

// --- Pattern 1: striped (sharded) concurrent hash map -------------------------
template <class K, class V>
class StripedHashMap {
public:
    explicit StripedHashMap(std::size_t stripes = 16) : shards_(stripes) {}

    void put(const K& key, V value) {
        Shard& s = shard_for(key);
        std::unique_lock lock(s.mu);          // exclusive: only this shard
        s.map[key] = std::move(value);
    }

    std::optional<V> get(const K& key) {
        Shard& s = shard_for(key);
        std::shared_lock lock(s.mu);          // shared: readers on this shard run together
        auto it = s.map.find(key);
        if (it == s.map.end()) return std::nullopt;
        return it->second;
    }

    std::size_t size() {
        std::size_t total = 0;
        for (auto& s : shards_) {
            std::shared_lock lock(s.mu);
            total += s.map.size();
        }
        return total;
    }

private:
    struct Shard {
        std::shared_mutex mu;
        std::unordered_map<K, V> map;
    };
    Shard& shard_for(const K& key) {
        return shards_[std::hash<K>{}(key) % shards_.size()];
    }
    std::deque<Shard> shards_;   // deque: elements are stable and non-movable OK
};

void demo_striped_map() {
    std::cout << "Demo 1: striped hash map -- shards let writers run in parallel\n";
    StripedHashMap<int, int> map(16);
    constexpr int kThreads = 8, kPer = 10000;

    std::vector<std::thread> ts;
    for (int t = 0; t < kThreads; ++t) {
        ts.emplace_back([&, t] {
            for (int i = 0; i < kPer; ++i) {
                int key = t * kPer + i;
                map.put(key, key * 2);
                (void)map.get(key);           // mixed read/write load
            }
        });
    }
    for (auto& th : ts) th.join();
    std::cout << "  inserted " << map.size() << " keys (expected "
              << kThreads * kPer << "); spot-check get(12345)="
              << map.get(12345).value_or(-1) << " (expected 24690) -> "
              << (map.size() == kThreads * kPer && map.get(12345) == 24690
                      ? "OK\n" : "MISMATCH\n");
}

// --- Pattern 2: RCU / copy-on-write for a read-mostly config ------------------
// Readers do ONE acquire-load and read an immutable snapshot: no lock, no CAS.
// The single writer copies, mutates, and release-swaps the pointer. Old versions
// are retired and freed at destruction (a stand-in for a real RCU grace period).
class RcuConfig {
public:
    struct Config {
        int version;
        int base;
        int derived;           // invariant: derived == base * base
    };

    RcuConfig() {
        current_.store(new Config{0, 1, 1}, std::memory_order_release);
    }
    ~RcuConfig() {
        delete current_.load(std::memory_order_relaxed);
        Node* r = retired_.load(std::memory_order_relaxed);
        while (r) { Node* nx = r->next; delete r->cfg; delete r; r = nx; }
    }

    // Wait-free read: grab the current immutable snapshot.
    const Config* read() const { return current_.load(std::memory_order_acquire); }

    // Single writer: publish a new consistent version, retire the old.
    void update(int new_base) {
        Config* next = new Config{0, new_base, new_base * new_base};
        Config* old = current_.load(std::memory_order_relaxed);
        next->version = old->version + 1;
        current_.store(next, std::memory_order_release);   // publish atomically
        retire(old);                                       // defer free
    }

private:
    struct Node { Config* cfg; Node* next; };
    void retire(Config* c) {
        Node* n = new Node{c, retired_.load(std::memory_order_relaxed)};
        while (!retired_.compare_exchange_weak(n->next, n,
                   std::memory_order_release, std::memory_order_relaxed)) {
        }
    }
    std::atomic<Config*> current_{nullptr};
    std::atomic<Node*> retired_{nullptr};
};

void demo_rcu_config() {
    std::cout << "Demo 2: RCU/COW -- lock-free readers see consistent snapshots\n";
    RcuConfig cfg;
    std::atomic<bool> stop{false};
    std::atomic<long long> reads{0}, inconsistent{0};

    std::thread writer([&] {
        for (int b = 2; b <= 200000; ++b) cfg.update(b);
        stop.store(true);
    });
    std::vector<std::thread> readers;
    for (int r = 0; r < 4; ++r) {
        readers.emplace_back([&] {
            while (!stop.load(std::memory_order_relaxed)) {
                const RcuConfig::Config* c = cfg.read();   // one atomic load
                ++reads;
                if (c->derived != c->base * c->base) ++inconsistent;  // torn?
            }
        });
    }
    writer.join();
    for (auto& t : readers) t.join();
    std::cout << "  " << reads.load() << " lock-free reads, inconsistent snapshots="
              << inconsistent.load() << " -> "
              << (inconsistent.load() == 0
                      ? "OK: every snapshot was internally consistent\n"
                      : "TORN SNAPSHOT\n");
}

}  // namespace curriculum


int main() {
    std::cout << "Day 45: Concurrent Data Structures -- Striped Locks and RCU\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_striped_map();
    std::cout << '\n';
    curriculum::demo_rcu_config();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. Lock striping: one mutex per shard, key -> shard by hash. Threads on\n"
        "     different shards never contend -> near-linear scaling for S locks.\n"
        "  2. Beware false sharing in the stripe array; pad the mutexes if hot.\n"
        "  3. RCU/COW: publish read-mostly data behind ONE atomic pointer. Readers\n"
        "     do a single acquire-load of an immutable snapshot -- no lock, no CAS.\n"
        "  4. Writers copy-update-swap; the hard part is the grace period -- when\n"
        "     is it safe to free the old version? (Here: deferred to destruction.)\n"
        "  5. Reach for striping/RCU before hand-rolling lock-free; often a well-\n"
        "     tuned lock beats a lock-free structure at low-to-moderate contention.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - kernel.org — "What is RCU, Fundamentally?" — read-copy-update: lock-free
//   reads with deferred reclamation of superseded versions —
//   https://www.kernel.org/doc/html/latest/RCU/whatisRCU.html
// - Wikipedia: Read-copy-update — the grace-period model and where striped
//   locking fits versus RCU —
//   https://en.wikipedia.org/wiki/Read-copy-update
// =============================================================================
