#include <cassert>
#include <cstdint>
#include <cstdio>
#include <limits>
#include <optional>
#include <string>
#include <vector>

/*
Exercise - Day 32: Undefined Behavior and Sanitizers
====================================================

Problem:
    You are hardening a small pricing helper library. Implement three
    UB-free primitives that a naive author would have written with
    undefined behavior, plus one bounds-safe search:

      1. checked_multiply(a, b) -> std::optional<int>
         Multiply two ints, returning std::nullopt if the mathematical
         product does not fit in `int` (signed overflow is UB, so you must
         DETECT it, not perform it). Use __builtin_mul_overflow.

      2. wrap_add(a, b) -> int
         Return the 2's-complement wraparound of a + b WITHOUT signed-
         overflow UB (compute in `unsigned`, cast back).

      3. safe_index(v, i) -> std::optional<int>
         Bounds-checked element access: return std::nullopt if i is out of
         range instead of the UB of reading v[i] past the end.

      4. first_negative(v) -> std::optional<std::size_t>
         Return the index of the first negative element, or nullopt. The
         loop must never read out of bounds.

Instructions:
    1. Fill in the TODO blocks so tests() passes.
    2. Compile clean, then re-run under sanitizers to prove UB-freedom:
         clang++ -std=c++20 -fsanitize=address,undefined -g exercise_day_32.cpp
    3. See solutions/solution_day_32.cpp only after attempting it.

Quiz:
Q1: Why is signed overflow UB but unsigned overflow defined?
A1: The standard defines unsigned arithmetic as modulo 2^N; signed overflow is
    left undefined so the optimizer may assume `a + 1 > a`, enabling loop and
    range optimizations. You must detect signed overflow, never perform it.

Q2: You add -fsanitize=address and a use-after-free "disappears". Why might a
    bug hide even under ASan?
A2: ASan only reports memory it controls; if the dangling pointer happens to
    land in a still-live allocation (re-used region) or the access is optimized
    away, it can be missed. Sanitizers reduce risk; they do not prove absence.

Q3: What does -fno-sanitize-recover=all do?
A3: Makes UBSan abort on the first violation instead of logging and continuing,
    so CI fails loudly rather than producing a noisy but "passing" run.
*/


namespace curriculum {

// TODO 1: detect signed-overflow instead of performing it (use
// __builtin_mul_overflow); return nullopt when the product does not fit.
std::optional<int> checked_multiply(int /*a*/, int /*b*/) {
    // TODO(you): implement overflow-checked multiply.
    return std::nullopt;
}

// TODO 2: defined 2's-complement wraparound via unsigned arithmetic.
int wrap_add(int /*a*/, int /*b*/) {
    // TODO(you): compute in unsigned, cast back to int.
    return 0;
}

// TODO 3: bounds-checked access; no UB on out-of-range index.
std::optional<int> safe_index(const std::vector<int>& /*v*/, std::size_t /*i*/) {
    // TODO(you): return nullopt when i is out of range, else v[i].
    return std::nullopt;
}

// TODO 4: first negative index without ever reading out of bounds.
std::optional<std::size_t> first_negative(const std::vector<int>& /*v*/) {
    // TODO(you): scan and return the first index whose value is < 0.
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
