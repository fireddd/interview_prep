#include <algorithm>
#include <cassert>
#include <cstdio>
#include <map>
#include <string>
#include <tuple>
#include <vector>

/*
Exercise - Day 27: auto, Structured Bindings, and Init-Statements
=================================================================

Problem:
    Implement three small functions in namespace `curriculum` that exercise the
    modern deduction/binding idioms. All are checked by `tests()` below.

    1. summarize(xs): return {min, max, average} of a non-empty vector<int> as a
       std::tuple so the caller can unpack it with structured bindings.
    2. lookup_symbol(book, id): use an if-init-statement `if (auto it = ...; ...)`
       to scope a map::find, and a structured binding to read the found Fill.
       Return the Fill's symbol, or "" when the id is absent.
    3. bump_scores(m, by): iterate the map with `auto& [name, score]` and add
       `by` to every value IN PLACE. Return the total of the values afterwards.

Quiz:
Q1: Deduce the type of `x` in `const int c = 0; auto x = c;`.
A1: int -- plain `auto` uses template-argument deduction, which strips top-level
    const and reference. Use `const auto&` / `decltype(auto)` to preserve them.

Q2: Why does `for (auto [k, v] : big_map)` hurt performance?
A2: it copies every key/value pair into the binding; prefer
    `for (const auto& [k, v] : big_map)` (or `auto&` to mutate in place).

Q3: What problem does `if (auto it = m.find(k); it != m.end())` solve?
A3: it scopes the iterator to the if/else, so it cannot leak or be misused after
    the branch -- and it keeps the search result next to the test that uses it.
*/


namespace curriculum {

// A tiny record type to unpack with structured bindings.
struct Fill { std::string symbol; double price; int qty; };

// Return {min, max, average}. Precondition: xs is non-empty.
std::tuple<int, int, double> summarize(const std::vector<int>& xs) {
    // TODO(you): compute lo/hi/sum in one pass and return the tuple.
    (void)xs;
    return {};
}

// Return the symbol for `id`, or "" if absent. Use an if-init-statement + binding.
std::string lookup_symbol(const std::map<std::string, Fill>& book,
                          const std::string& id) {
    // TODO(you): if (auto it = book.find(id); it != book.end()) { ... }
    (void)book;
    (void)id;
    return {};
}

// Add `by` to every value in place (via `auto& [k, v]`); return the new total.
int bump_scores(std::map<std::string, int>& m, int by) {
    // TODO(you): mutate each value through a non-const structured binding.
    (void)m;
    (void)by;
    return 0;
}

}  // namespace curriculum


static void tests() {
    auto [lo, hi, avg] = curriculum::summarize({5, 2, 9, 1, 7});
    assert(lo == 1);
    assert(hi == 9);
    assert(avg > 4.79 && avg < 4.81);  // 24 / 5 == 4.8

    std::map<std::string, curriculum::Fill> book{
        {"A", {"AAPL", 191.0, 100}}, {"M", {"MSFT", 430.0, 50}}};
    assert(curriculum::lookup_symbol(book, "M") == "MSFT");
    assert(curriculum::lookup_symbol(book, "A") == "AAPL");
    assert(curriculum::lookup_symbol(book, "Z") == "");

    std::map<std::string, int> scores{{"alice", 91}, {"bob", 88}};
    int total = curriculum::bump_scores(scores, 10);
    assert(scores["alice"] == 101);
    assert(scores["bob"] == 98);
    assert(total == 199);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
