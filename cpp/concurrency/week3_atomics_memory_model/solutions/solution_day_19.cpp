#include <cassert>
#include <cstddef>
#include <cstdio>
#include <list>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

/*
Solution - Day 19: Thread-Safe LRU Cache
========================================

Reference implementation of the O(1), thread-safe LRU cache.

Key ideas:
    - order_ : std::list<pair<K,V>> in recency order. front == most recent,
      back == eviction victim. Splicing to front / popping the back are O(1) and
      do not invalidate iterators to other nodes.
    - index_: unordered_map<K, list::iterator> for O(1) lookup; stores a stable
      handle to the list node, not a value copy.
    - mu_  : ONE std::mutex, held for the entire body of BOTH get() and put(),
      because the two structures share one compound invariant (map keys/iterators
      must exactly match the list). get() is a WRITER: on a hit it splices the
      node to the front, so it needs the exclusive lock, not a reader lock.
*/

namespace curriculum {

template <class K, class V>
class LRUCache {
public:
    explicit LRUCache(std::size_t capacity) : capacity_(capacity) {}

    std::optional<V> get(const K& key) {
        std::scoped_lock lock(mu_);
        auto it = index_.find(key);
        if (it == index_.end()) return std::nullopt;
        // Move the hit node to the front (most-recently-used). O(1) splice keeps
        // it->second valid.
        order_.splice(order_.begin(), order_, it->second);
        return it->second->second;
    }

    void put(const K& key, V value) {
        std::scoped_lock lock(mu_);
        auto it = index_.find(key);
        if (it != index_.end()) {
            it->second->second = std::move(value);
            order_.splice(order_.begin(), order_, it->second);
            return;
        }
        order_.emplace_front(key, std::move(value));
        index_[key] = order_.begin();
        if (index_.size() > capacity_) {
            const K& victim = order_.back().first;
            index_.erase(victim);
            order_.pop_back();
        }
    }

    std::size_t size() const {
        std::scoped_lock lock(mu_);
        return index_.size();
    }

    bool check_invariant() const {
        std::scoped_lock lock(mu_);
        if (index_.size() != order_.size()) return false;
        if (index_.size() > capacity_) return false;
        for (const auto& [key, iter] : index_) {
            if (iter->first != key) return false;
        }
        return true;
    }

private:
    std::size_t capacity_;
    std::list<std::pair<K, V>> order_;
    std::unordered_map<K, typename std::list<std::pair<K, V>>::iterator> index_;
    mutable std::mutex mu_;
};

}  // namespace curriculum

static void tests() {
    using curriculum::LRUCache;

    {
        LRUCache<int, std::string> c(2);
        c.put(1, "one");
        c.put(2, "two");
        auto v1 = c.get(1);
        assert(v1 && *v1 == "one");
        c.put(3, "three");
        assert(!c.get(2));
        assert(c.get(1));
        assert(c.get(3));
        assert(c.size() == 2);
        assert(c.check_invariant());
    }

    {
        LRUCache<int, int> c(2);
        c.put(1, 10);
        c.put(2, 20);
        c.put(1, 11);
        auto v = c.get(1);
        assert(v && *v == 11);
        c.put(3, 30);
        assert(!c.get(2));
        assert(c.get(1) && *c.get(1) == 11);
        assert(c.check_invariant());
    }

    {
        constexpr int kThreads = 8;
        constexpr int kOps = 10000;
        constexpr int kKeys = 128;
        LRUCache<int, int> c(32);

        std::vector<std::thread> ts;
        for (int t = 0; t < kThreads; ++t) {
            ts.emplace_back([&c, t] {
                unsigned rng = static_cast<unsigned>(t) * 2654435761u + 1u;
                for (int i = 0; i < kOps; ++i) {
                    rng = rng * 1103515245u + 12345u;
                    int key = static_cast<int>((rng >> 16) % kKeys);
                    if ((rng & 1u) == 0u) {
                        c.put(key, key * 10);
                    } else {
                        auto v = c.get(key);
                        assert(!v || *v == key * 10);
                    }
                }
            });
        }
        for (auto& th : ts) th.join();
        assert(c.size() <= 32);
        assert(c.check_invariant());
    }
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
