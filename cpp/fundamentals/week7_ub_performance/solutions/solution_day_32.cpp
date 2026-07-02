#include <cassert>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <optional>
#include <string>
#include <vector>

/*
Solution - Day 32: Undefined Behavior and Sanitizers
====================================================
Complete, UB-free implementation. Build:
  clang++ -std=c++20 -Wall -Wextra -O2 solution_day_32.cpp -o day32
  clang++ -std=c++20 -fsanitize=address,undefined -g solution_day_32.cpp
*/


namespace curriculum {

std::optional<int> checked_multiply(int a, int b) {
    int result;
    if (__builtin_mul_overflow(a, b, &result)) return std::nullopt;
    return result;
}

int wrap_add(int a, int b) {
    return static_cast<int>(static_cast<unsigned>(a) + static_cast<unsigned>(b));
}

std::optional<int> safe_index(const std::vector<int>& v, std::size_t i) {
    if (i >= v.size()) return std::nullopt;
    return v[i];
}

std::optional<std::size_t> first_negative(const std::vector<int>& v) {
    for (std::size_t i = 0; i < v.size(); ++i)
        if (v[i] < 0) return i;
    return std::nullopt;
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;
    const int big = std::numeric_limits<int>::max();

    // checked_multiply: in-range product is returned, overflow -> nullopt.
    auto ok = checked_multiply(1000, 1000);
    assert(ok.has_value() && *ok == 1'000'000);
    assert(!checked_multiply(big, 2).has_value());
    assert(!checked_multiply(big, big).has_value());
    auto neg = checked_multiply(-4, 5);
    assert(neg.has_value() && *neg == -20);

    // wrap_add: defined 2's-complement wraparound.
    assert(wrap_add(2, 3) == 5);
    assert(wrap_add(big, 1) == std::numeric_limits<int>::min());

    // safe_index: bounds-checked access.
    std::vector<int> v{5, -3, 8, -1};
    auto in_range = safe_index(v, 2);
    assert(in_range.has_value() && *in_range == 8);
    assert(!safe_index(v, 99).has_value());
    assert(!safe_index(v, v.size()).has_value());

    // first_negative: index of first element < 0.
    auto fn = first_negative(v);
    assert(fn.has_value() && *fn == 1);
    std::vector<int> pos{1, 2, 3};
    assert(!first_negative(pos).has_value());
    assert(!first_negative(std::vector<int>{}).has_value());
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
