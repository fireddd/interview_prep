#include <cstddef>
#include <iostream>
#include <list>
#include <optional>
#include <string>
#include <unordered_map>
#include <utility>
#include <vector>

/*
Capstone: LRU Cache (std::list + std::unordered_map)
====================================================

A Least-Recently-Used cache with O(1) get and put. This is the canonical
container-composition interview problem and a real HFT building block (symbol
metadata caches, reference-data caches, memoized computations).

Design:
    - std::list<pair<Key,Value>>  : recency order. front() = most recently used,
      back() = least recently used (the eviction victim).
    - std::unordered_map<Key, list::iterator> : O(1) lookup from key to its node.

Why this pair works:
    - std::list iterators are STABLE: splice() moves a node without invalidating
      its iterator, so the map's stored iterators stay valid across reordering.
    - splice() re-links a node in O(1) with no allocation or element copy -- this
      is what makes "touch on access" cheap enough for the hot path.
    - unordered_map gives amortized O(1) key -> node resolution.

Complexity: get() and put() are both O(1) average.

Extend it by adding: thread safety (a mutex or sharding), a TTL policy, hit/miss
metrics, or a pmr/arena allocator for the list nodes to kill malloc jitter.
*/


namespace curriculum {

template <typename Key, typename Value>
class LruCache {
public:
    explicit LruCache(std::size_t capacity) : capacity_(capacity) {
        map_.reserve(capacity);                  // pin the table: no mid-run rehash
    }

    // O(1): look up, and on hit move the node to the front (most-recent).
    std::optional<Value> get(const Key& key) {
        auto it = map_.find(key);
        if (it == map_.end()) return std::nullopt;
        // splice the found node to the front of the recency list, O(1).
        items_.splice(items_.begin(), items_, it->second);
        return it->second->second;               // iterator -> pair -> value
    }

    // O(1): insert or update, mark most-recent, evict LRU if over capacity.
    void put(const Key& key, Value value) {
        auto it = map_.find(key);
        if (it != map_.end()) {                  // update existing
            it->second->second = std::move(value);
            items_.splice(items_.begin(), items_, it->second);
            return;
        }
        if (items_.size() >= capacity_) evict_lru();
        items_.emplace_front(key, std::move(value));
        map_[key] = items_.begin();              // stable iterator into the list
    }

    bool contains(const Key& key) const { return map_.find(key) != map_.end(); }
    std::size_t size() const { return items_.size(); }

    // Debug helper: keys most-recent -> least-recent.
    std::vector<Key> recency_order() const {
        std::vector<Key> out;
        out.reserve(items_.size());
        for (const auto& [k, v] : items_) out.push_back(k);
        return out;
    }

private:
    void evict_lru() {
        const Key& victim = items_.back().first; // least-recently used
        map_.erase(victim);
        items_.pop_back();
    }

    std::size_t capacity_;
    std::list<std::pair<Key, Value>> items_;                       // recency order
    std::unordered_map<Key, typename std::list<std::pair<Key, Value>>::iterator> map_;
};

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

void demo() {
    std::cout << "Demo: LRU cache with capacity 3\n";
    LruCache<int, std::string> cache(3);
    cache.put(1, "AAPL");
    cache.put(2, "MSFT");
    cache.put(3, "GOOG");                        // order: 3,2,1

    // Touch key 1 -> becomes most-recent. Order: 1,3,2
    std::cout << "  get(1)=" << cache.get(1).value_or("<miss>") << '\n';

    // Insert key 4 -> capacity exceeded, evict LRU (key 2). Order: 4,1,3
    cache.put(4, "AMZN");
    std::cout << "  get(2)=" << cache.get(2).value_or("<miss>")
              << " (evicted as least-recently-used)\n";

    std::cout << "  recency (MRU->LRU):";
    for (int k : cache.recency_order()) std::cout << ' ' << k;
    std::cout << '\n';

    // Update existing key: value changes, recency refreshed, size unchanged.
    cache.put(3, "GOOGL");
    std::cout << "  get(3)=" << cache.get(3).value_or("<miss>")
              << " size=" << cache.size() << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: LRU Cache (std::list + std::unordered_map)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "std::list for O(1) recency reordering via splice",
        "std::unordered_map for O(1) key -> node lookup",
        "stable list iterators stored as map values",
        "O(1) get and put with LRU eviction",
        "reserve() to avoid mid-run rehash on the hot path"
    });
    curriculum::demo();
    return 0;
}
