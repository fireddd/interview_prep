#include <cstddef>
#include <iostream>
#include <numeric>
#include <span>
#include <string>
#include <string_view>
#include <vector>

/*
Exercise - Day 31: std::string_view and std::span
=================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: What exactly does a string_view store?
A1: a pointer to the first character and a length -- it owns no memory.

Q2: Why can `std::string_view sv = func_returning_string();` be undefined behavior?
A2: the returned std::string is a temporary destroyed at the end of the full
    expression, so sv immediately dangles.

Q3: What invalidates a std::span into a std::vector?
A3: any reallocation (e.g. push_back growth) -- the span points at the old buffer.

*/


namespace curriculum {

// Reference solution helpers -------------------------------------------------

// Split "a,b,c" into views without copying, using string_view slicing.
std::vector<std::string_view> split(std::string_view s, char delim) {
    std::vector<std::string_view> parts;
    std::size_t start = 0;
    while (start <= s.size()) {
        std::size_t pos = s.find(delim, start);
        if (pos == std::string_view::npos) {
            parts.push_back(s.substr(start));
            break;
        }
        parts.push_back(s.substr(start, pos - start));
        start = pos + 1;
    }
    return parts;
}

// Works over any contiguous int range via span.
double average(std::span<const int> xs) {
    if (xs.empty()) return 0.0;
    return static_cast<double>(std::accumulate(xs.begin(), xs.end(), 0L)) / xs.size();
}

void solution_views() {
    std::cout << "Solution: zero-copy split + span average\n";
    std::string csv = "AAPL,MSFT,NVDA";
    for (auto field : split(csv, ',')) std::cout << "  field=[" << field << "]\n";
    std::vector<int> v{2, 4, 6, 8};
    std::cout << "  average(all)=" << average(v)
              << " average(first 2)=" << average(std::span<const int>{v}.first(2)) << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 31: string_view & span\n";
    std::cout << "  - Trim and slice a string_view with no allocation.\n";
    std::cout << "  - Write a span-based function that works on vector and array.\n";
    std::cout << "  - Keep the backing store alive for the lifetime of a view.\n";

    // TODO: extract the value after '=' as a view (no copy).
    std::string_view kv = "symbol=AAPL";
    auto eq = kv.find('=');
    std::string_view value = kv.substr(eq + 1);
    std::cout << "    value view=[" << value << "]\n";

    // TODO: sum the middle three elements via a subspan.
    std::vector<int> data{10, 20, 30, 40, 50};
    std::span<int> all = data;
    auto mid = all.subspan(1, 3);              // {20,30,40}
    std::cout << "    subspan sum=" << std::accumulate(mid.begin(), mid.end(), 0) << '\n';

    // Correct lifetime: own the string, then view it.
    std::string owner = std::string("kept-alive");
    std::string_view sv = owner;
    std::cout << "    safe view over owned string=[" << sv << "]\n";
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_views();
    return 0;
}
