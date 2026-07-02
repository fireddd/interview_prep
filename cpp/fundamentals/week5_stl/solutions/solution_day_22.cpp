#include <cassert>
#include <cstddef>
#include <cstdio>
#include <string>
#include <unordered_map>
#include <vector>

/*
Solution - Day 22: Associative and Unordered Containers
=======================================================
Complete, working implementation.
*/


namespace curriculum {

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
