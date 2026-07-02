// lru_cache_stub.cpp -- YOUR DRILL (implement, then compile & run)
// Compile: clang++ -std=c++20 -Wall -Wextra -O2 -pthread lru_cache_stub.cpp
//
// Implement an O(1) get/put LRU cache. The canonical container-composition
// question and a real HFT building block (symbol/reference-data caches).
// Target: ~15 minutes. Firms: HRT, Jump, Optiver/IMC, Citadel Securities.
//
// Design: std::list<pair<Key,Value>> in recency order (front = MRU, back = LRU)
// plus std::unordered_map<Key, list::iterator> for O(1) lookup. list iterators
// stay valid across splice(), so stored iterators survive reordering.
//
// Hints:
//   get:  find key; on hit splice its node to items_.begin() and return value.
//   put:  if present -> update value + splice to front; else if full ->
//         erase items_.back().first from the map and pop_back(); then
//         emplace_front and record map_[key] = items_.begin().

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
        map_.reserve(capacity);
    }

    // O(1): on hit, move the node to the front (most-recent) and return its value.
    std::optional<Value> get(const Key& key) {
        // TODO(you): lookup; on hit splice to front and return the value.
        (void)key;
        return std::nullopt;
    }

    // O(1): insert or update, mark most-recent, evict LRU if over capacity.
    void put(const Key& key, Value value) {
        // TODO(you): update-or-insert with front-splice and LRU eviction.
        (void)key; (void)value;
    }

    bool contains(const Key& key) const { return map_.find(key) != map_.end(); }
    std::size_t size() const { return items_.size(); }

private:
    [[maybe_unused]] std::size_t capacity_;
    std::list<std::pair<Key, Value>> items_;
    std::unordered_map<Key, typename std::list<std::pair<Key, Value>>::iterator> map_;
};

}  // namespace drill

static void tests() {
    using drill::LruCache;
    LruCache<int, int> c(3);

    c.put(1, 10);
    c.put(2, 20);
    c.put(3, 30);
    assert(c.size() == 3);

    assert(c.get(1) == 10);

    c.put(4, 40);
    assert(!c.contains(2) && "key 2 should have been evicted as LRU");
    assert(c.contains(1) && c.contains(3) && c.contains(4));
    assert(c.get(2) == std::nullopt);
    assert(c.size() == 3);

    c.put(3, 33);
    assert(c.get(3) == 33);
    assert(c.size() == 3);

    c.put(5, 50);
    assert(!c.contains(1) && "key 1 should have been evicted");
    assert(c.contains(3) && c.contains(4) && c.contains(5));

    assert(c.get(999) == std::nullopt);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
