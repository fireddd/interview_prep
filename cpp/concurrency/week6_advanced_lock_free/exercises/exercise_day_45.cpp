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
Exercise -- Day 45: Concurrent data structures -- striped map + RCU
=================================================================

Two pragmatic designs you reach for before hand-rolling CAS. Fill in the stubs so
the asserts pass. Study content/day_45_concurrent_data_structures.cpp first.

StripedHashMap (lock striping / sharding):
  - The map is split into S shards, each with its OWN shared_mutex + unordered_map.
    A key hashes to a shard; threads on different shards never contend.
  - put(): find the shard for key, take its UNIQUE (write) lock, insert/overwrite.
  - get(): find the shard for key, take its SHARED (read) lock, look up and return
    the value or nullopt. shard_for() and size() are provided.

RcuConfig (copy-on-write publication for read-mostly data):
  - Readers do ONE acquire-load of an immutable snapshot -- read() is provided.
  - update(): build a whole new Config with the invariant derived == base*base,
    set its version to old+1, release-store it into current_ (publish), then
    retire() the old version (deferred free). retire() and read() are provided.
  - Reclamation is honest: old snapshots are freed only in the destructor, standing
    in for a real RCU grace period; a live reader may still hold the old pointer.

Quiz:
Q1: Why does lock striping scale where one global mutex does not?
A1: independent shards have independent locks, so up to S operations on distinct
    shards proceed in parallel; one global mutex serializes every operation.
Q2: In the RCU pattern, why are readers effectively zero-cost?
A2: a reader does a single acquire-load of an immutable snapshot -- no lock, no
    CAS, no writes -- and the writer never mutates a published version in place.
Q3: When is it safe to free an old RCU snapshot, and why defer to destruction here?
A3: only after every reader that captured it has finished (the grace period); we
    defer frees until all threads join because tracking readers precisely needs
    hazard pointers / epochs, which this lesson does not build.
*/

namespace curriculum {

// --- Pattern 1: striped (sharded) concurrent hash map -------------------------
template <class K, class V>
class StripedHashMap {
public:
    explicit StripedHashMap(std::size_t stripes = 16) : shards_(stripes) {}

    void put(const K& key, V value) {
        // TODO(you): get the shard for key via shard_for(key), take a UNIQUE
        // (write) lock on shard.mu, then shard.map[key] = std::move(value).
        (void)key;
        (void)value;
    }

    std::optional<V> get(const K& key) {
        // TODO(you): get the shard for key, take a SHARED (read) lock on shard.mu,
        // find key; return its value, or std::nullopt if absent.
        (void)key;
        return std::nullopt;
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

    // Wait-free read: grab the current immutable snapshot.
    const Config* read() const { return current_.load(std::memory_order_acquire); }

    // Single writer: publish a new consistent version, retire the old.
    void update(long long new_base) {
        // TODO(you): build next = new Config{0, new_base, new_base*new_base};
        // set next->version = current version + 1; release-store next into
        // current_ (publish atomically); then retire(old) to defer its free.
        (void)new_base;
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
    assert(map.size() == static_cast<std::size_t>(kThreads) * kPer);   // fails first if get/put stubbed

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
