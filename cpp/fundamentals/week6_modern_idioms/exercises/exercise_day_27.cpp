#include <array>
#include <iostream>
#include <map>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 27: auto, Structured Bindings, and Init-Statements
=================================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: Deduce the type of `x` in `const int c = 0; auto x = c;`.
A1: int -- `auto` uses template deduction and strips top-level const and &.

Q2: Why does `for (auto [k, v] : big_map)` hurt performance?
A2: it copies every key/value pair; use `for (const auto& [k, v] : big_map)`.

Q3: What problem does `if (auto it = m.find(k); it != m.end())` solve?
A3: it scopes the iterator to the if/else so it cannot leak or be misused after.

*/


namespace curriculum {

// Reference solution helpers -------------------------------------------------

// A tiny record type to unpack with structured bindings.
struct Fill { std::string symbol; double price; int qty; };

// Return multiple values via a tuple so callers can use structured bindings.
std::tuple<int, int, double> summarize(const std::vector<int>& xs) {
    int lo = xs.front(), hi = xs.front(), sum = 0;
    for (int x : xs) { lo = std::min(lo, x); hi = std::max(hi, x); sum += x; }
    return {lo, hi, static_cast<double>(sum) / xs.size()};
}

void solution_structured() {
    std::cout << "Solution: structured bindings + init-statement\n";
    std::map<std::string, Fill> book{
        {"A", {"AAPL", 191.0, 100}}, {"M", {"MSFT", 430.0, 50}}};

    // const auto& avoids copying each Fill.
    for (const auto& [id, fill] : book) {
        std::cout << "  " << id << ": " << fill.symbol
                  << " x" << fill.qty << " @ " << fill.price << '\n';
    }

    // init-statement scopes the iterator to this if/else.
    if (auto it = book.find("M"); it != book.end()) {
        const auto& [id, fill] = *it;
        std::cout << "  found " << id << " -> " << fill.symbol << '\n';
    }

    auto [lo, hi, avg] = summarize({5, 2, 9, 1, 7});
    std::cout << "  summary lo=" << lo << " hi=" << hi << " avg=" << avg << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 27: auto & structured bindings\n";
    std::cout << "  - Iterate a map with const auto& [k, v] and mutate values via auto&.\n";
    std::cout << "  - Return three stats as a tuple and unpack them at the call site.\n";
    std::cout << "  - Use an if-init-statement to scope a find() iterator.\n";

    // TODO: replace the copying loop below with `const auto& [name, score]`
    // and confirm no per-element copy happens.
    std::map<std::string, int> scores{{"alice", 91}, {"bob", 88}};
    for (const auto& [name, score] : scores) {         // <-- already const-ref here
        std::cout << "    " << name << '=' << score << '\n';
    }

    // TODO: use a switch init-statement to classify the count.
    switch (int n = static_cast<int>(scores.size()); n) {
        case 0:  std::cout << "    no scores\n"; break;
        default: std::cout << "    have " << n << " scores\n"; break;
    }

    // Sanity check on auto deduction (should compile):
    const int c = 7;
    auto copy = c;                 // int, mutable
    copy += 1;
    static_assert(std::is_same_v<decltype(copy), int>);
    std::cout << "    auto-copied and mutated: " << copy << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_structured();
    return 0;
}
