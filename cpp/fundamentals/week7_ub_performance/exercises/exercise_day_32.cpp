#include <cstdint>
#include <iostream>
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
    undefined behavior, and one bug-finder:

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
         Return the index of the first negative element, or nullopt. This is
         a correctness warm-up whose loop must never read out of bounds.

Instructions:
    1. Fill in the TODO blocks.
    2. Compile clean, then re-run under sanitizers to prove UB-freedom:
         g++ -std=c++20 -fsanitize=address,undefined -g exercise_day_32.cpp
    3. Compare against solution_demo() only after attempting it.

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

// TODO 1: detect signed-overflow instead of performing it.
std::optional<int> checked_multiply(int a, int b) {
    int result;
    if (__builtin_mul_overflow(a, b, &result)) return std::nullopt;
    return result;
}

// TODO 2: defined 2's-complement wraparound via unsigned.
int wrap_add(int a, int b) {
    return static_cast<int>(static_cast<unsigned>(a) + static_cast<unsigned>(b));
}

// TODO 3: bounds-checked access; no UB on out-of-range index.
std::optional<int> safe_index(const std::vector<int>& v, std::size_t i) {
    if (i >= v.size()) return std::nullopt;
    return v[i];
}

// TODO 4: first negative index without ever reading out of bounds.
std::optional<std::size_t> first_negative(const std::vector<int>& v) {
    for (std::size_t i = 0; i < v.size(); ++i)
        if (v[i] < 0) return i;
    return std::nullopt;
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 32: Undefined Behavior and Sanitizers\n";
    std::cout << "  - Implement checked_multiply / wrap_add / safe_index / first_negative.\n";
    std::cout << "  - Rebuild with -fsanitize=address,undefined and confirm silence.\n";
    std::cout << "  - Add a test that WOULD overflow and confirm you return nullopt.\n";
}

void solution_demo() {
    using namespace curriculum;
    const int big = std::numeric_limits<int>::max();

    auto ok = checked_multiply(1000, 1000);
    auto overflow = checked_multiply(big, 2);
    std::cout << "  checked_multiply(1000,1000) = " << (ok ? *ok : -1) << '\n';
    std::cout << "  checked_multiply(INT_MAX,2) overflowed? "
              << std::boolalpha << !overflow.has_value() << '\n';

    std::cout << "  wrap_add(INT_MAX, 1) = " << wrap_add(big, 1)
              << " (defined wraparound)\n";

    std::vector<int> v{5, -3, 8, -1};
    auto in_range = safe_index(v, 2);
    auto out = safe_index(v, 99);
    std::cout << "  safe_index(v,2) = " << (in_range ? *in_range : -999)
              << "  safe_index(v,99) valid? " << out.has_value() << '\n';

    auto fn = first_negative(v);
    std::cout << "  first_negative index = " << (fn ? static_cast<long>(*fn) : -1)
              << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
