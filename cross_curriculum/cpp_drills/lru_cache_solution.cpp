// lru_cache_solution.cpp -- REFERENCE
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread lru_cache_solution.cpp
//
// Drill: an O(1) get/put LRU cache. The canonical container-composition question
// and a real HFT building block (symbol/reference-data caches, memoized calcs).
// Asked at HRT, Jump, Optiver/IMC, Citadel Securities, Tower, Headlands, Flow.
//
// Design (mirrors cpp/fundamentals/.../capstone_lru_cache.cpp):
//   - std::list<pair<Key,Value>>: recency order. front() = most-recently-used,
//     back() = least-recently-used (the eviction victim).
//   - std::unordered_map<Key, list::iterator>: O(1) key -> node lookup.
// list iterators are STABLE across splice(), so the map's stored iterators stay
// valid while nodes are reordered; splice() re-links a node in O(1) with no
// allocation or copy. get() and put() are both O(1) average.

#include <cassert>
#include <cstddef>
#include <cstdio>
#include <list>
#include <optional>
#include <unordered_map>
#include <utility>

namespace drill {

template <class Key, class Value>
class LruCache {
public:
    explicit LruCache(std::size_t capacity) : capacity_(capacity) {
        map_.reserve(capacity);                      // pin the table: no mid-run rehash
    }

    // O(1): on hit, move the node to the front (most-recent) and return its value.
    std::optional<Value> get(const Key& key) {
        auto it = map_.find(key);
        if (it == map_.end()) return std::nullopt;
        items_.splice(items_.begin(), items_, it->second);   // touch: O(1) relink
        return it->second->second;
    }

    // O(1): insert or update, mark most-recent, evict LRU if over capacity.
    void put(const Key& key, Value value) {
        auto it = map_.find(key);
        if (it != map_.end()) {                      // update existing
            it->second->second = std::move(value);
            items_.splice(items_.begin(), items_, it->second);
            return;
        }
        if (items_.size() >= capacity_) {            // evict least-recently-used
            map_.erase(items_.back().first);
            items_.pop_back();
        }
        items_.emplace_front(key, std::move(value));
        map_[key] = items_.begin();                  // stable iterator into the list
    }

    bool contains(const Key& key) const { return map_.find(key) != map_.end(); }
    std::size_t size() const { return items_.size(); }

private:
    std::size_t capacity_;
    std::list<std::pair<Key, Value>> items_;         // recency order (MRU front)
    std::unordered_map<Key, typename std::list<std::pair<Key, Value>>::iterator> map_;
};

}  // namespace drill

static void tests() {
    using drill::LruCache;
    LruCache<int, int> c(3);

    c.put(1, 10);
    c.put(2, 20);
    c.put(3, 30);                        // recency MRU->LRU: 3,2,1
    assert(c.size() == 3);

    // Touch 1 -> becomes MRU. Order: 1,3,2. Victim is now 2.
    assert(c.get(1) == 10);

    // Insert 4 -> capacity exceeded, evict LRU (2). Order: 4,1,3.
    c.put(4, 40);
    assert(!c.contains(2) && "key 2 should have been evicted as LRU");
    assert(c.contains(1) && c.contains(3) && c.contains(4));
    assert(c.get(2) == std::nullopt);
    assert(c.size() == 3);

    // Update existing key: value changes, recency refreshes, size unchanged.
    c.put(3, 33);
    assert(c.get(3) == 33);
    assert(c.size() == 3);

    // 3 is now MRU (from the put). Order: 3,4,1  -> next victim is 1.
    c.put(5, 50);                        // evict 1
    assert(!c.contains(1) && "key 1 should have been evicted");
    assert(c.contains(3) && c.contains(4) && c.contains(5));

    // Miss returns nullopt.
    assert(c.get(999) == std::nullopt);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
