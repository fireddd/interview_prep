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
Exercise - Day 19: Thread-Safe LRU Cache
========================================

Problem
-------
Implement an O(1), thread-safe LRU cache in the two TODO stubs below:

    std::optional<V> get(const K& key);   // O(1); on a hit, make key newest
    void put(const K& key, V value);      // O(1); insert/update; evict if full

Design you must use:
    - order_ : std::list<pair<K,V>>  in recency order. front == most recent,
      back == least recent (the eviction victim). Splicing a node to the front
      and popping the back are O(1) and do not invalidate other iterators.
    - index_: std::unordered_map<K, list::iterator>  for O(1) lookup. It stores
      an ITERATOR (a stable handle to a list node), not a copy of the value.
    - mu_  : a single std::mutex. Take it for the WHOLE body of BOTH get() and
      put(). Use std::scoped_lock (RAII) so it releases on every exit path.

Rules:
    - get() must move the found node to the front (that is a WRITE to the list).
    - put() on an existing key updates the value and moves it to the front.
    - put() on a new key inserts at the front; if size now exceeds capacity,
      erase the back node from BOTH order_ and index_ (keep them in sync).

The tests() harness below FAILS (assert) until your stubs are correct.

Quiz (know these cold for interviews)
-------------------------------------
Q1: Why guard both structures with ONE mutex instead of one lock per structure?
A1: The map and list encode a single COMPOUND INVARIANT -- every map iterator
    must point at a live list node and the two must hold the same set of keys.
    An operation crosses both structures (put inserts into the list AND the map;
    eviction erases from both). Two separate locks let another thread observe an
    in-between state: the map naming a node the list hasn't wired up (or already
    deleted -> a dangling iterator, which is undefined behavior when followed).
    One lock covering both makes each operation atomic w.r.t. the invariant.

Q2: get() "only looks up a value". Why must it still take the exclusive lock?
A2: Because in an LRU, get() MUTATES recency: on a hit it splices the node to
    the front of the list, writing the list's pointers. Two get()s under a
    read-only lock could splice concurrently and tear the linked list. get() is
    a writer, so it needs the same exclusive lock as put().

Q3: When does std::shared_mutex (many readers OR one writer) help a cache?
A3: Only when lookups are true reads that do NOT reorder -- a read-mostly cache
    with fixed contents or recency tracked out-of-band. For a CLASSIC LRU it
    does not help: get() moves the node, so "readers" need exclusive access
    anyway. Even for read-mostly data, weigh reader-lock overhead and possible
    writer starvation.
*/

namespace curriculum {

template <class K, class V>
class LRUCache {
public:
    explicit LRUCache(std::size_t capacity) : capacity_(capacity) {}

    // TODO(you): O(1). If key is absent, return std::nullopt. If present, move
    // its node to the front of order_ (most-recently-used) and return the value.
    // Take mu_ for the whole body (std::scoped_lock).
    std::optional<V> get(const K& /*key*/) {
        // Remove this stub and implement the real logic.
        return std::nullopt;
    }

    // TODO(you): O(1). If key exists, update its value and move it to the front.
    // Otherwise insert a new node at the front and record its iterator in
    // index_. If index_.size() now exceeds capacity_, evict the back node from
    // BOTH order_ and index_. Take mu_ for the whole body (std::scoped_lock).
    void put(const K& /*key*/, V /*value*/) {
        // Remove this stub and implement the real logic.
    }

    std::size_t size() const {
        std::scoped_lock lock(mu_);
        return index_.size();
    }

    // Provided: verifies the compound invariant. Call with no other threads
    // active. True iff map/list sizes agree, size <= capacity, and every map
    // iterator points at a node whose key round-trips.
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

// ---------------------------------------------------------------------------
// Test harness: fails (assert) until get()/put() are correct.
// ---------------------------------------------------------------------------
static void tests() {
    using curriculum::LRUCache;

    // --- Single-threaded correctness: eviction order + recency on hit ---------
    {
        LRUCache<int, std::string> c(2);
        c.put(1, "one");
        c.put(2, "two");                 // [2, 1]
        auto v1 = c.get(1);              // hit -> [1, 2]
        assert(v1 && *v1 == "one");
        c.put(3, "three");               // over cap -> evict 2 (LRU). [3, 1]
        assert(!c.get(2));               // 2 was evicted
        assert(c.get(1));                // 1 survived because get(1) refreshed it
        assert(c.get(3));
        assert(c.size() == 2);
        assert(c.check_invariant());
    }

    // --- Update path: put on existing key updates value AND recency -----------
    {
        LRUCache<int, int> c(2);
        c.put(1, 10);
        c.put(2, 20);                    // [2, 1]
        c.put(1, 11);                    // update -> value 11, and 1 newest [1, 2]
        auto v = c.get(1);
        assert(v && *v == 11);
        c.put(3, 30);                    // evict LRU == 2. [3, 1]
        assert(!c.get(2));
        assert(c.get(1) && *c.get(1) == 11);
        assert(c.check_invariant());
    }

    // --- Concurrent smoke test: many threads, invariant must survive ----------
    {
        constexpr int kThreads = 8;
        constexpr int kOps = 10000;
        constexpr int kKeys = 128;
        LRUCache<int, int> c(32);        // capacity < keyspace -> forces eviction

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
                        assert(!v || *v == key * 10);  // no torn/garbage values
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
