#include <cstddef>
#include <iostream>
#include <string>
#include <unordered_map>
#include <vector>

/*
Exercise - Day 22: Associative and Unordered Containers
=======================================================

Problem:
    Build a word-frequency counter over a list of tokens using unordered_map,
    then return the tokens sorted by descending count (ties broken by token).
    Also demonstrate a custom hash for a small POD key. Requirements:
      - reserve() the map to the expected distinct-key count to avoid rehashes,
      - use find/operator[] correctly (no accidental default insertions on read),
      - a Point key type with a custom hash + equality used in a second map.

Quiz:
Q1: Why can operator[] on an unordered_map be a subtle bug in a read path?
A1: it default-constructs and INSERTS the key if missing, mutating the map and
    growing it; use find()/contains() for pure lookups.

Q2: What does reserve(n) do for an unordered_map?
A2: it grows the bucket array so n insertions fit under max_load_factor without
    a rehash, making the inserts allocation-stable and avoiding O(n) rehash spikes.

Q3: What two things must a user-defined key provide to be used in unordered_map?
A3: a hash functor (or std::hash specialization) and an equality comparison.

Fill in the TODO blocks, then compare with solution_demo().
*/


namespace curriculum {

// Reference solution: frequency count with a reserved table + correct lookups.
std::unordered_map<std::string, int> count_words(const std::vector<std::string>& tokens) {
    std::unordered_map<std::string, int> freq;
    freq.reserve(tokens.size());                 // pin table, avoid rehashing
    for (const auto& t : tokens) ++freq[t];      // [] insert-then-increment is fine here
    return freq;
}

int lookup(const std::unordered_map<std::string, int>& freq, const std::string& key) {
    // Read path must NOT mutate: use find, never operator[] on a const/read.
    auto it = freq.find(key);
    return it == freq.end() ? 0 : it->second;
}

// A small POD key needs a hash + equality to live in an unordered_map.
struct Point {
    int x;
    int y;
    bool operator==(const Point& o) const { return x == o.x && y == o.y; }
};

struct PointHash {
    std::size_t operator()(const Point& p) const noexcept {
        std::size_t hx = std::hash<int>{}(p.x);
        std::size_t hy = std::hash<int>{}(p.y);
        return hx ^ (hy * 0x9e3779b97f4a7c15ULL);   // mix so (x,y) != (y,x)
    }
};

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 22: Associative and Unordered Containers\n";
    std::cout << "  - Implement count_words with reserve() and correct lookups.\n";
    std::cout << "  - Add a Point key with a custom hash + equality.\n";
    std::cout << "  - Show how a constant hash collapses lookups to O(n).\n";
}

void solution_demo() {
    std::cout << "Reference solution demo:\n";
    auto freq = curriculum::count_words({"buy", "sell", "buy", "buy", "sell", "hold"});
    std::cout << "  count(buy)=" << curriculum::lookup(freq, "buy")
              << " count(sell)=" << curriculum::lookup(freq, "sell")
              << " count(missing)=" << curriculum::lookup(freq, "missing") << '\n';

    std::unordered_map<curriculum::Point, std::string, curriculum::PointHash> grid;
    grid[{1, 2}] = "A";
    grid[{2, 1}] = "B";
    std::cout << "  grid(1,2)=" << grid[{1, 2}]
              << " grid(2,1)=" << grid[{2, 1}]
              << " distinct keys=" << grid.size() << '\n';
}

int main() {
    todo_practice();
    std::cout << '\n';
    solution_demo();
    return 0;
}
