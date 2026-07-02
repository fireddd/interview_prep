#include <atomic>
#include <cassert>
#include <cstdio>
#include <deque>
#include <functional>
#include <optional>
#include <shared_mutex>
#include <thread>
#include <unordered_map>
#include <vector>

/*
Reference solution -- Day 45: striped hash map + RCU/COW config.
StripedHashMap shards the map into S independent (shared_mutex + unordered_map)
shards; a key hashes to a shard so writers on distinct shards run in parallel,
put() takes a unique lock, get() a shared lock. RcuConfig publishes read-mostly
data behind ONE atomic Config*: readers do a single acquire-load of an immutable
snapshot (no lock, no CAS); the single writer builds a new version, release-stores
it, and retires the old one. Reclamation is honest -- old versions are freed only
in the destructor (a stand-in for a real RCU grace period), because a live reader
may still hold the old pointer.

Note: libc++ here does NOT support std::atomic<std::shared_ptr<T>>, so RCU uses a
plain std::atomic<Config*> with deferred deletion rather than a shared_ptr.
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
    std::deque<Shard> shards_;   // deque: elements are stable (Shard is non-movable)
};

// --- Pattern 2: RCU / copy-on-write for a read-mostly config ------------------
class RcuConfig {
public:
    struct Config {
        long long version;
        long long base;
        long long derived;      // invariant: derived == base * base
    };

    RcuConfig() {
        current_.store(new Config{0, 1, 1}, std::memory_order_release);
    }
    ~RcuConfig() {
        delete current_.load(std::memory_order_relaxed);
        Node* r = retired_.load(std::memory_order_relaxed);
        while (r) { Node* nx = r->next; delete r->cfg; delete r; r = nx; }
    }

    const Config* read() const { return current_.load(std::memory_order_acquire); }

    void update(long long new_base) {
        Config* next = new Config{0, new_base, new_base * new_base};
        Config* old = current_.load(std::memory_order_relaxed);
        next->version = old->version + 1;
        current_.store(next, std::memory_order_release);   // publish atomically
        retire(old);                                       // defer the free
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

}  // namespace curriculum

static void tests() {
    using curriculum::RcuConfig;
    using curriculum::StripedHashMap;

    // 1) striped map: disjoint concurrent inserts, then concurrent gets.
    StripedHashMap<int, int> map(16);
    constexpr int kThreads = 8, kPer = 10000;
    std::vector<std::thread> ins;
    for (int t = 0; t < kThreads; ++t)
        ins.emplace_back([&, t] {
            for (int i = 0; i < kPer; ++i) { int k = t * kPer + i; map.put(k, k * 2); }
        });
    for (auto& th : ins) th.join();
    assert(map.size() == static_cast<std::size_t>(kThreads) * kPer);

    std::atomic<int> mism{0};
    std::vector<std::thread> gets;
    for (int t = 0; t < kThreads; ++t)
        gets.emplace_back([&, t] {
            for (int i = 0; i < kPer; ++i) {
                int k = t * kPer + i;
                auto v = map.get(k);
                if (!v || *v != k * 2) mism.fetch_add(1, std::memory_order_relaxed);
            }
        });
    for (auto& th : gets) th.join();
    assert(mism.load() == 0);
    assert(map.get(-1) == std::nullopt);

    // 2) RCU/COW: 1 writer + N readers; every snapshot internally consistent.
    {
        RcuConfig cfg;
        const auto* c0 = cfg.read();
        assert(c0->base == 1 && c0->derived == 1);
        std::atomic<bool> stop{false};
        std::atomic<long long> bad{0};
        constexpr long long kUpdates = 100000;
        std::thread writer([&] {
            for (long long b = 2; b <= kUpdates; ++b) cfg.update(b);
            stop.store(true, std::memory_order_relaxed);
        });
        std::vector<std::thread> readers;
        for (int r = 0; r < 4; ++r)
            readers.emplace_back([&] {
                while (!stop.load(std::memory_order_relaxed)) {
                    const auto* c = cfg.read();
                    if (c->derived != c->base * c->base) bad.fetch_add(1, std::memory_order_relaxed);
                }
            });
        writer.join();
        for (auto& t : readers) t.join();
        assert(bad.load() == 0);
        const auto* fin = cfg.read();
        assert(fin->base == kUpdates && fin->derived == kUpdates * kUpdates);
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
