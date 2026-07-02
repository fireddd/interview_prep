#include <cassert>
#include <cstddef>
#include <cstdio>
#include <numeric>
#include <span>
#include <string>
#include <string_view>
#include <vector>

/*
Exercise - Day 31: std::string_view and std::span
=================================================

Problem:
    Implement the zero-copy view helpers in `curriculum`.

    1. split(s, delim): split s into a vector<string_view> WITHOUT copying any
       characters, using string_view::find + substr. A trailing delimiter yields
       a final empty view; "" yields one empty view.
    2. average(xs): compute the mean of a std::span<const int> (0.0 when empty),
       so the same function works over a vector or a C array.
    3. value_after(kv, delim): return the view of everything AFTER the first
       `delim` (e.g. value_after("symbol=AAPL", '=') -> "AAPL"). No allocation.

Quiz:
Q1: What exactly does a string_view store?
A1: a pointer to the first character and a length -- it owns no memory and does
    not null-terminate.

Q2: Why can `std::string_view sv = func_returning_string();` be undefined behavior?
A2: the returned std::string is a temporary destroyed at the end of the full
    expression, so sv immediately dangles.

Q3: What invalidates a std::span into a std::vector?
A3: any reallocation (e.g. push_back growth) -- the span still points at the old,
    freed buffer.
*/


namespace curriculum {

// Split into views without copying. Includes a trailing empty field if s ends
// with delim; splitting "" yields a single empty view.
std::vector<std::string_view> split(std::string_view s, char delim) {
    // TODO(you): walk with find(delim, start) + substr; push each slice.
    (void)s;
    (void)delim;
    return {};
}

// Mean over any contiguous int range; 0.0 for an empty span.
double average(std::span<const int> xs) {
    // TODO(you): accumulate then divide by xs.size(); guard the empty case.
    (void)xs;
    return 0.0;
}

// View of everything after the first `delim`; empty view if delim is absent-at-end.
std::string_view value_after(std::string_view kv, char delim) {
    // TODO(you): find delim, then substr(pos + 1).
    (void)kv;
    (void)delim;
    return {};
}

}  // namespace curriculum


static void tests() {
    auto parts = curriculum::split("AAPL,MSFT,NVDA", ',');
    assert(parts.size() == 3);
    assert(parts[0] == "AAPL");
    assert(parts[1] == "MSFT");
    assert(parts[2] == "NVDA");

    auto trailing = curriculum::split("a,", ',');
    assert(trailing.size() == 2);
    assert(trailing[0] == "a");
    assert(trailing[1] == "");

    std::vector<int> v{2, 4, 6, 8};
    assert(curriculum::average(std::span<const int>{v}) == 5.0);
    assert(curriculum::average(std::span<const int>{v}.first(2)) == 3.0);  // (2+4)/2
    assert(curriculum::average(std::span<const int>{}) == 0.0);

    int carr[]{1, 2, 3, 4, 5};
    assert(curriculum::average(std::span<const int>{carr}) == 3.0);

    assert(curriculum::value_after("symbol=AAPL", '=') == "AAPL");
    assert(curriculum::value_after("k=", '=') == "");
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
