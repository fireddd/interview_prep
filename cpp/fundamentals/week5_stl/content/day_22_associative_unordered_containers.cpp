#include <cstddef>
#include <cstdint>
#include <functional>
#include <iostream>
#include <map>
#include <set>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

/*
Day 22: Associative and Unordered Containers
============================================

Two families of key-value/key containers with very different guarantees:

Topics Covered:
    1. std::map / std::set     - ordered, balanced BST (red-black), O(log n)
    2. std::unordered_map/set  - hash table, average O(1), worst O(n)
    3. hashing: std::hash, buckets, and how a key maps to a bucket
    4. load factor and rehashing; reserve()/max_load_factor()
    5. custom hash + equality for user-defined key types
    6. when ordering matters (range queries, lower_bound) vs pure lookup

Expert checkpoints:
    - Explain why map is O(log n) and unordered_map is amortized O(1).
    - Define load factor and describe when a rehash happens (and its cost).
    - Show how a bad hash degrades unordered_map to O(n) (collision chains).
    - HFT angle: unordered_map for symbol->state lookups, reserve() to pin the
      table and avoid mid-session rehashes; map when you need ordered iteration
      or lower_bound over a price ladder. Node-based => pointer chasing; a flat
      hash map (e.g. abseil/robin-hood) is often the real HFT choice.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// map keeps keys sorted; iteration is in-order and lower_bound is O(log n).
void demo_ordered_map() {
    std::cout << "Demo: std::map ordered keys and range queries\n";
    std::map<int, std::string> book{{100, "a"}, {103, "b"}, {101, "c"}};
    std::cout << "  in-order iteration:\n";
    for (const auto& [price, id] : book) {
        std::cout << "    " << price << " -> " << id << '\n';
    }
    // lower_bound: first key >= 101. This is why an ordered map models a price
    // ladder well -- you can walk levels from a given price.
    auto it = book.lower_bound(101);
    std::cout << "  lower_bound(101)=" << it->first << '\n';
}

// unordered_map is a hash table: no ordering, but average O(1) lookup.
void demo_unordered_lookup() {
    std::cout << "Demo: std::unordered_map average O(1) lookup\n";
    std::unordered_map<std::string, int> qty;
    qty["AAPL"] = 100;
    qty["MSFT"] = 200;
    // find returns end() on miss; operator[] would INSERT a default on miss.
    if (auto it = qty.find("AAPL"); it != qty.end()) {
        std::cout << "  AAPL qty=" << it->second << '\n';
    }
    std::cout << "  contains MSFT=" << std::boolalpha << qty.contains("MSFT") << '\n';
}

// Load factor = size / bucket_count. Crossing max_load_factor triggers a rehash.
void demo_load_factor() {
    std::cout << "Demo: load factor and rehashing\n";
    std::unordered_map<int, int> m;
    std::cout << "  initial buckets=" << m.bucket_count()
              << " max_load_factor=" << m.max_load_factor() << '\n';
    std::size_t last_buckets = m.bucket_count();
    for (int i = 0; i < 100; ++i) {
        m[i] = i;
        if (m.bucket_count() != last_buckets) {
            std::cout << "  rehashed at size=" << m.size()
                      << " buckets=" << m.bucket_count()
                      << " load=" << m.load_factor() << '\n';
            last_buckets = m.bucket_count();
        }
    }
    // A rehash re-buckets every element -> O(n) spike and iterator invalidation.
}

// reserve() up front pins the table so the hot path never pays for a rehash.
void demo_reserve_pin() {
    std::cout << "Demo: reserve() pins the table to avoid mid-session rehash\n";
    std::unordered_map<int, int> m;
    m.reserve(1000);                       // ensure room for 1000 without rehash
    std::size_t buckets = m.bucket_count();
    for (int i = 0; i < 1000; ++i) m[i] = i;
    std::cout << "  buckets stable across 1000 inserts=" << std::boolalpha
              << (buckets == m.bucket_count()) << '\n';
}

// A user-defined key needs a hash and an equality. Show a custom specialization.
struct Symbol {
    std::string exchange;
    std::string ticker;
    bool operator==(const Symbol& o) const {
        return exchange == o.exchange && ticker == o.ticker;
    }
};

struct SymbolHash {
    std::size_t operator()(const Symbol& s) const noexcept {
        // Combine field hashes; a good combiner spreads bits to avoid collisions.
        std::size_t h1 = std::hash<std::string>{}(s.exchange);
        std::size_t h2 = std::hash<std::string>{}(s.ticker);
        return h1 ^ (h2 * 0x9e3779b97f4a7c15ULL + (h1 << 6) + (h1 >> 2));
    }
};

void demo_custom_hash() {
    std::cout << "Demo: custom hash + equality for a user key type\n";
    std::unordered_map<Symbol, int, SymbolHash> positions;
    positions[{"NASDAQ", "AAPL"}] = 500;
    positions[{"NYSE", "IBM"}] = -100;
    std::cout << "  NASDAQ/AAPL position="
              << positions[{"NASDAQ", "AAPL"}] << '\n';
    // A poor hash (e.g. returning a constant) piles every key into one bucket,
    // turning average O(1) lookups into O(n) collision-chain scans.
}

}  // namespace curriculum


int main() {
    std::cout << "Day 22: Associative and Unordered Containers\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "std::map/std::set ordered, O(log n), range queries",
        "std::unordered_map/set hash table, average O(1)",
        "std::hash, buckets, key-to-bucket mapping",
        "load factor, max_load_factor, and rehashing cost",
        "custom hash + equality for user-defined keys",
        "reserve() to avoid mid-session rehashes"
    });
    curriculum::demo_ordered_map();
    curriculum::demo_unordered_lookup();
    curriculum::demo_load_factor();
    curriculum::demo_reserve_pin();
    curriculum::demo_custom_hash();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::unordered_map: buckets, hashing, and average O(1)
//   lookup with worst-case O(n) collision chains.
//   https://en.cppreference.com/w/cpp/container/unordered_map
// - cppreference — unordered_map::load_factor / max_load_factor: when a
//   rehash happens and how reserve() pins the table to avoid it.
//   https://en.cppreference.com/w/cpp/container/unordered_map/load_factor
// - cppreference — std::hash: specialize it (plus operator==) for your own key
//   types; a poor hash degrades the table to O(n).
//   https://en.cppreference.com/w/cpp/utility/hash
// - cppreference — std::map: the ordered red-black-tree container; use it when
//   you need lower_bound / ordered iteration over a price ladder.
//   https://en.cppreference.com/w/cpp/container/map
// =============================================================================
