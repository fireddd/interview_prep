#include <cstddef>
#include <iostream>
#include <list>
#include <mutex>
#include <optional>
#include <string>
#include <thread>
#include <unordered_map>
#include <utility>
#include <vector>

/*
Day 19: Thread-Safe LRU Cache
=============================

An LRU (Least-Recently-Used) cache holds at most `capacity` key->value pairs.
When it is full and a new key arrives, it evicts the key that was touched
longest ago. "Touched" means read OR written: every get() and put() makes its
key the most-recently-used. You have almost certainly solved the single-threaded
version on LeetCode (#146). This lesson is about the part interviews at trading
firms and infra teams actually care about: making it correct when many threads
hammer it at once.

The single-threaded design (the O(1) trick):
    - std::list<pair<K,V>>  -- a doubly linked list holding the entries in
      recency order: front == most recent, back == least recent (the eviction
      victim). A list is chosen because splicing a node to the front and popping
      the back are O(1) and, crucially, DON'T invalidate iterators to *other*
      nodes.
    - std::unordered_map<K, list::iterator>  -- maps a key to the list node that
      holds it, so lookup is O(1). We store an *iterator* (a stable handle to a
      list node), not a copy of the value.
  get(k): find k in the map -> splice its node to the list front -> return value.
  put(k,v): if k exists, update value + splice to front; else insert at front and
  add to map; if size now exceeds capacity, evict the back node (erase it from
  BOTH the list and the map).

Why concurrency is the whole point here. There are TWO data structures, and they
encode ONE fact together -- this is a *compound invariant*:

    (I) every iterator stored in the map points at a live node of the list, and
        the set of keys in the map exactly equals the set of keys in the list.

If (I) ever breaks -- the map names a node the list already deleted (a dangling
iterator -> undefined behavior when dereferenced), or the list holds a node the
map forgot -- the cache is corrupt. A data race is: two threads touch the same
memory with no synchronization and at least one writes; the C++ standard says
the whole program's behavior is then undefined (it may crash, loop, or silently
lie). Because get() and put() BOTH mutate the list (they move a node to the
front) and put() also mutates the map, every public operation is a writer.

The fix, and the trap. Guard BOTH structures with ONE std::mutex (a lock only
one thread may hold at a time), and take it for the ENTIRE body of get() and
put(). The tempting-but-wrong idea is "get() only reads, give it a cheaper lock,
or a separate lock from put()." Two separate locks would let thread B observe
the map after put() inserted into it but before put() spliced the list -- B sees
key present in map, follows the iterator, and the list node isn't wired up yet.
The invariant spans both structures, so ONE lock must cover both. And get() is
NOT a reader: on a hit it splices the node to the front, which writes the list's
pointers. That is why get() takes the same exclusive lock as put().

HFT/systems angle. This exact object sits on hot paths: a symbol->last-price
cache, a connection pool, a compiled-query cache. Contention on the single mutex
becomes the bottleneck, so we finish with the two standard scaling moves:
sharding (N independent caches, key hashed to a shard) and a note on why
std::shared_mutex usually does NOT help a classic LRU.

What you will be able to do after this lesson:
    - Implement an O(1) LRU with list + unordered_map<K, list::iterator>.
    - State the compound invariant and prove why one mutex (not two) protects it.
    - Explain why get() must take the exclusive lock even though it "reads".
    - Shard a cache to cut lock contention ~N-fold, and say what precision costs.
    - Say when std::shared_mutex helps a cache and when it hurts.

Interview checkpoints:
    - "Why can't get() use a reader lock while put() uses a writer lock?"
    - "Draw the interleaving where two separate locks corrupt the cache."
    - "You have 32 cores melting on one cache mutex. Fix it. What do you lose?"
    - "When would std::shared_mutex actually speed this cache up?"
*/

namespace curriculum {

// ---------------------------------------------------------------------------
// A correct, thread-safe LRU cache. One mutex guards the compound invariant.
// ---------------------------------------------------------------------------
template <class K, class V>
class LRUCache {
public:
    explicit LRUCache(std::size_t capacity) : capacity_(capacity) {}

    // O(1). On a hit, MOVES the node to the front (most-recently-used) -- this
    // is a WRITE to the list, so we take the exclusive lock, not a reader lock.
    std::optional<V> get(const K& key) {
        std::scoped_lock lock(mu_);          // RAII: unlocks on every exit path
        auto it = index_.find(key);
        if (it == index_.end()) return std::nullopt;
        // it->second is a list iterator; splice moves that node to the front of
        // order_ in O(1) without invalidating it or any other iterator.
        order_.splice(order_.begin(), order_, it->second);
        return it->second->second;           // ->first is key, ->second is value
    }

    // O(1). Insert or update; evict the least-recently-used node if over cap.
    void put(const K& key, V value) {
        std::scoped_lock lock(mu_);
        auto it = index_.find(key);
        if (it != index_.end()) {            // update path
            it->second->second = std::move(value);
            order_.splice(order_.begin(), order_, it->second);
            return;
        }
        // insert path: new node at the front, then record its iterator.
        order_.emplace_front(key, std::move(value));
        index_[key] = order_.begin();
        if (index_.size() > capacity_) {     // over capacity -> evict the back
            const K& victim = order_.back().first;
            index_.erase(victim);            // remove from map ...
            order_.pop_back();               // ... and list, together (invariant)
        }
    }

    std::size_t size() const {
        std::scoped_lock lock(mu_);
        return index_.size();
    }

    // Verifies the compound invariant (I). Call with NO other threads active.
    // Returns true iff map and list agree in size, every map iterator points at
    // a node whose key round-trips, and size never exceeds capacity.
    bool check_invariant() const {
        std::scoped_lock lock(mu_);
        if (index_.size() != order_.size()) return false;
        if (index_.size() > capacity_) return false;
        for (const auto& [key, iter] : index_) {
            if (iter->first != key) return false;   // iterator must point at key
        }
        return true;
    }

private:
    std::size_t capacity_;
    // order_.front() is most-recently-used, order_.back() is the eviction victim.
    std::list<std::pair<K, V>> order_;
    std::unordered_map<K, typename std::list<std::pair<K, V>>::iterator> index_;
    mutable std::mutex mu_;                  // mutable: const methods still lock
};

// A single mutex-guarded std::cout so interleaved thread output stays readable
// (<syncstream> is not available on this libc++). This is a teaching aid, not
// part of the cache.
std::mutex g_cout_mu;
template <class... Args>
void say(Args&&... args) {
    std::scoped_lock lock(g_cout_mu);
    (std::cout << ... << args);
}

// ---------------------------------------------------------------------------
// Demo 1: the single-threaded semantics -- eviction order and recency updates.
// ---------------------------------------------------------------------------
void demo_single_threaded_semantics() {
    std::cout << "Demo 1: single-threaded LRU semantics (capacity 2)\n";
    LRUCache<int, std::string> cache(2);

    cache.put(1, "one");
    cache.put(2, "two");                 // cache: [2, 1]  (front=most recent)
    // get(1) makes 1 most-recent, so 2 becomes the eviction victim.
    auto v1 = cache.get(1);              // cache: [1, 2]
    std::cout << "  get(1) = " << (v1 ? *v1 : "MISS") << "\n";
    cache.put(3, "three");               // over cap -> evict 2. cache: [3, 1]

    auto miss = cache.get(2);            // 2 was evicted
    auto hit  = cache.get(3);
    std::cout << "  get(2) = " << (miss ? *miss : "MISS")
              << "  (evicted because get(1) refreshed 1's recency)\n";
    std::cout << "  get(3) = " << (hit ? *hit : "MISS") << "\n";
    std::cout << "  size   = " << cache.size()
              << (cache.check_invariant() ? "  invariant OK\n" : "  CORRUPT\n");
}

// ---------------------------------------------------------------------------
// Demo 2: the FAILURE. What "get() only reads" gets wrong, narrated as the
// exact interleaving that corrupts the compound invariant under two locks.
// We describe it rather than run UB, because a data race may *appear* to work.
// ---------------------------------------------------------------------------
void demo_why_one_lock() {
    std::cout << "Demo 2: why get() and put() need the SAME lock (the trap)\n";
    std::cout <<
        "  Tempting: 'get() only looks things up, give it a separate/reader lock.'\n"
        "  But the invariant spans TWO structures. With put() under lock A and\n"
        "  get() under lock B, this interleaving corrupts the cache:\n\n"
        "    put(k): order_.emplace_front(k,v)   // node exists in list\n"
        "    -- context switch, put() has NOT yet done index_[k] = iter --\n"
        "    get(k): index_.find(k)              // under a DIFFERENT lock\n"
        "            ... map/list disagree; or worse, mid-splice pointers are\n"
        "            half-written and get() follows a dangling iterator -> UB\n\n"
        "  Also: get() itself splices the node to the front -- that WRITES the\n"
        "  list. A read-only lock would permit two get()s to splice the same\n"
        "  node concurrently: a torn doubly-linked list. So get() is a WRITER.\n"
        "  Rule: one std::mutex, held for the whole body of BOTH get() and put().\n";
}

// ---------------------------------------------------------------------------
// Demo 3: correctness under real concurrency. Many threads get/put at once;
// afterward the compound invariant must still hold. Run this under
// ThreadSanitizer (-fsanitize=thread) to prove there are no data races.
// ---------------------------------------------------------------------------
void demo_concurrent_stress() {
    std::cout << "Demo 3: 8 threads x 20000 mixed get/put, then verify invariant\n";
    constexpr int kThreads = 8;
    constexpr int kOpsPerThread = 20000;
    constexpr int kKeySpace = 256;       // keys collide -> real contention/eviction
    LRUCache<int, int> cache(64);        // capacity < key space forces eviction

    std::vector<std::thread> threads;
    for (int t = 0; t < kThreads; ++t) {
        threads.emplace_back([&cache, t] {
            // A cheap deterministic PRNG (no <random> needed): a linear
            // congruential generator seeded per thread.
            unsigned rng = static_cast<unsigned>(t) * 2654435761u + 1u;
            for (int i = 0; i < kOpsPerThread; ++i) {
                rng = rng * 1103515245u + 12345u;
                int key = static_cast<int>((rng >> 16) % kKeySpace);
                if ((rng & 1u) == 0u) {
                    cache.put(key, key * 10);
                } else {
                    auto v = cache.get(key);
                    // If present, the value must be the one put() stored. A race
                    // could return a torn/garbage value; this catches that.
                    if (v && *v != key * 10) {
                        say("  CORRUPTION: key ", key, " -> ", *v, "\n");
                    }
                }
            }
        });
    }
    for (auto& th : threads) th.join();

    std::cout << "  final size = " << cache.size() << " (capacity 64)\n";
    std::cout << "  invariant  = "
              << (cache.check_invariant() ? "OK, map and list agree, no corruption\n"
                                          : "CORRUPT\n");
}

// ---------------------------------------------------------------------------
// A sharded LRU: N independent caches, key -> shard by hash % N. Each shard has
// its OWN mutex, so threads hitting different shards never contend. This cuts
// lock contention ~N-fold. The cost: recency is now per-shard, not global -- a
// key hot in shard 0 can't protect a key in shard 1 from eviction, so the hit
// rate is slightly worse than a single global LRU. In practice this trade is
// almost always worth it on multi-core hot paths.
// ---------------------------------------------------------------------------
template <class K, class V>
class ShardedLRUCache {
public:
    ShardedLRUCache(std::size_t total_capacity, std::size_t shards)
        : shards_(shards) {
        std::size_t per = (total_capacity + shards - 1) / shards;  // ceil-divide
        for (std::size_t i = 0; i < shards; ++i) {
            table_.push_back(std::make_unique<LRUCache<K, V>>(per));
        }
    }

    std::optional<V> get(const K& key) { return shard_for(key).get(key); }
    void put(const K& key, V value)    { shard_for(key).put(key, std::move(value)); }

    bool check_all_invariants() const {
        for (const auto& s : table_) {
            if (!s->check_invariant()) return false;
        }
        return true;
    }

private:
    LRUCache<K, V>& shard_for(const K& key) {
        std::size_t h = std::hash<K>{}(key) % shards_;
        return *table_[h];
    }
    std::size_t shards_;
    std::vector<std::unique_ptr<LRUCache<K, V>>> table_;
};

// ---------------------------------------------------------------------------
// Demo 4: the sharded wrapper works correctly under the same stress. This shows
// the design is sound; measuring the throughput win needs a benchmark harness,
// but the mechanism (independent mutexes -> parallel non-contending ops) is the
// point. Also states the shared_mutex verdict.
// ---------------------------------------------------------------------------
void demo_sharded_and_shared_mutex() {
    std::cout << "Demo 4: sharded LRU (16 shards) under concurrent stress\n";
    constexpr int kThreads = 8;
    constexpr int kOpsPerThread = 20000;
    constexpr int kKeySpace = 4096;
    ShardedLRUCache<int, int> cache(/*total_capacity=*/1024, /*shards=*/16);

    std::vector<std::thread> threads;
    for (int t = 0; t < kThreads; ++t) {
        threads.emplace_back([&cache, t] {
            unsigned rng = static_cast<unsigned>(t) * 40503u + 7u;
            for (int i = 0; i < kOpsPerThread; ++i) {
                rng = rng * 1103515245u + 12345u;
                int key = static_cast<int>((rng >> 16) % kKeySpace);
                if ((rng & 1u) == 0u) cache.put(key, key * 10);
                else                  (void)cache.get(key);
            }
        });
    }
    for (auto& th : threads) th.join();

    std::cout << "  all shard invariants = "
              << (cache.check_all_invariants() ? "OK\n" : "CORRUPT\n");
    std::cout <<
        "  Sharding: threads on different shards take different mutexes and run\n"
        "  in parallel -> ~N-fold less contention. Cost: recency is per-shard,\n"
        "  so global-LRU precision (and hit rate) drops slightly.\n"
        "  std::shared_mutex verdict for a CLASSIC LRU: it does NOT help, because\n"
        "  get() moves the node to the front -- a write -- so 'readers' need the\n"
        "  exclusive lock anyway. shared_mutex only wins for a read-mostly cache\n"
        "  where lookups do NOT reorder (e.g. fixed contents, or recency tracked\n"
        "  approximately/out-of-band). Even then, weigh reader-lock overhead and\n"
        "  potential writer starvation before reaching for it.\n";
}

}  // namespace curriculum

int main() {
    std::cout << "Day 19: Thread-Safe LRU Cache\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::demo_single_threaded_semantics();
    std::cout << '\n';
    curriculum::demo_why_one_lock();
    std::cout << '\n';
    curriculum::demo_concurrent_stress();
    std::cout << '\n';
    curriculum::demo_sharded_and_shared_mutex();

    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout <<
        "  1. O(1) LRU = std::list<pair<K,V>> (recency order) + unordered_map<K,\n"
        "     list::iterator> (O(1) lookup). Front=newest, back=eviction victim.\n"
        "  2. The two structures share ONE compound invariant: the map's keys and\n"
        "     iterators must exactly match the list. Guard both with ONE mutex.\n"
        "  3. get() is a WRITER: on a hit it splices the node to the front. It\n"
        "     must take the same exclusive lock as put() -- a reader lock is wrong.\n"
        "  4. Two separate locks let a thread observe map/list disagreement or a\n"
        "     dangling iterator -> undefined behavior. One lock, whole-body, RAII.\n"
        "  5. Scale by SHARDING: N caches, key hashed to a shard, one mutex each\n"
        "     -> ~N-fold less contention, at the cost of global-LRU precision.\n"
        "  6. std::shared_mutex does NOT help a classic LRU (get() writes); it\n"
        "     only helps read-mostly caches whose lookups don't reorder.\n";
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::shared_mutex -- reader/writer locking, and why it does
//   NOT help a classic LRU whose get() mutates recency (every read writes)
//   https://en.cppreference.com/w/cpp/thread/shared_mutex
// - cppreference: std::mutex -- the single lock that makes get()+put()+evict()
//   one indivisible critical section over the map and recency list
//   https://en.cppreference.com/w/cpp/thread/mutex
// - Anthony Williams, "C++ Concurrency in Action" (2nd ed.), Ch.6 -- designing
//   lock-based concurrent data structures and reducing lock granularity.
// =============================================================================
