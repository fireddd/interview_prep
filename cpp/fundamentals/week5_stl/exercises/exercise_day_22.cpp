#include <cassert>
#include <cstddef>
#include <cstdio>
#include <string>
#include <unordered_map>
#include <vector>

/*
Exercise - Day 22: Associative and Unordered Containers
=======================================================

Problem:
    Build a word-frequency counter over a list of tokens using unordered_map,
    then read counts back WITHOUT mutating the table. Also demonstrate a custom
    hash for a small POD key. Requirements:
      - count_words: reserve() the map to the expected distinct-key count to avoid
        rehashes, then tally each token,
      - lookup: a pure read that returns 0 for a missing key and must NOT insert
        (use find(), never operator[] on the read path),
      - a Point key type with a custom hash + equality usable in a second map.

Quiz:
Q1: Why can operator[] on an unordered_map be a subtle bug in a read path?
A1: it default-constructs and INSERTS the key if missing, mutating the map and
    growing it; use find()/contains() for pure lookups.

Q2: What does reserve(n) do for an unordered_map?
A2: it grows the bucket array so n insertions fit under max_load_factor without
    a rehash, making the inserts allocation-stable and avoiding O(n) rehash spikes.

Q3: What two things must a user-defined key provide to be used in unordered_map?
A3: a hash functor (or std::hash specialization) and an equality comparison.

Fill in the TODO blocks so tests() passes, then compare with the solution file.
*/


namespace curriculum {

// Count occurrences of each token. Reserve up front, then tally.
std::unordered_map<std::string, int> count_words(const std::vector<std::string>& tokens) {
    std::unordered_map<std::string, int> freq;
    // TODO(you): reserve(tokens.size()) then increment freq[t] for each token.
    (void)tokens;
    return freq;
}

// Pure read: return the count, or 0 if absent. MUST NOT insert.
int lookup(const std::unordered_map<std::string, int>& freq, const std::string& key) {
    // TODO(you): use find(); return 0 when key is absent.
    (void)freq;
    (void)key;
    return -1;   // wrong sentinel on purpose
}

// A small POD key needs a hash + equality to live in an unordered_map.
struct Point {
    int x;
    int y;
    bool operator==(const Point& o) const { return x == o.x && y == o.y; }
};

struct PointHash {
    std::size_t operator()(const Point& p) const noexcept {
        // TODO(you): combine hashes of x and y so (x,y) and (y,x) differ.
        (void)p;
        return 0;   // constant hash -> everything collides (wrong, but compiles)
    }
};

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    auto freq = count_words({"buy", "sell", "buy", "buy", "sell", "hold"});
    assert(lookup(freq, "buy") == 3);
    assert(lookup(freq, "sell") == 2);
    assert(lookup(freq, "hold") == 1);
    assert(lookup(freq, "missing") == 0);

    // lookup must be a pure read: the table size must not change.
    const std::size_t before = freq.size();
    (void)lookup(freq, "definitely_absent");
    assert(freq.size() == before);

    // Custom-hash map distinguishes (1,2) from (2,1).
    std::unordered_map<Point, std::string, PointHash> grid;
    grid[{1, 2}] = "A";
    grid[{2, 1}] = "B";
    assert(grid.size() == 2);
    assert(grid.at({1, 2}) == "A");
    assert(grid.at({2, 1}) == "B");

    // The hash itself should separate the two keys (not a constant).
    PointHash h;
    assert(h(Point{1, 2}) != h(Point{2, 1}));
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
