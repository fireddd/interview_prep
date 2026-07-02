#include <array>
#include <cstdint>
#include <iostream>
#include <string_view>
#include <type_traits>

/*
Exercise - Day 29: constexpr, consteval, constinit
==================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: constexpr vs consteval?
A1: constexpr MAY run at compile time (else run time); consteval MUST run at
    compile time -- every call is an immediate, folded call.

Q2: What does constinit guarantee, and how does it differ from const?
A2: it guarantees constant (compile-time) initialization of a static/thread-local,
    avoiding the init-order fiasco, but the object remains mutable.

Q3: Why is if constexpr different from a normal if with a compile-time condition?
A3: the untaken branch is discarded (not instantiated), so it may contain code
    valid only for the other type.

*/


namespace curriculum {

// Reference solution helpers -------------------------------------------------

// constexpr: integer power, usable at compile time or run time.
constexpr std::uint64_t ipow(std::uint64_t base, unsigned exp) {
    std::uint64_t r = 1;
    for (unsigned i = 0; i < exp; ++i) r *= base;
    return r;
}

// consteval: must fold at compile time.
consteval std::size_t checked_len(std::string_view s) { return s.size(); }

// constexpr table of squares, built by a loop at compile time.
constexpr std::array<int, 8> make_squares() {
    std::array<int, 8> t{};
    for (int i = 0; i < 8; ++i) t[i] = i * i;
    return t;
}

// if constexpr branch selection.
template <class T>
constexpr int type_tag(const T&) {
    if constexpr (std::is_integral_v<T>)             return 1;
    else if constexpr (std::is_floating_point_v<T>)  return 2;
    else                                             return 0;
}

void solution_constexpr() {
    std::cout << "Solution: constexpr / consteval / if constexpr / tables\n";
    constexpr auto p = ipow(2, 10);
    static_assert(p == 1024);
    constexpr auto n = checked_len("fixed");
    static_assert(n == 5);
    constexpr auto sq = make_squares();
    static_assert(sq[4] == 16);
    std::cout << "  2^10=" << p << " len=" << n << " squares[5]=" << sq[5] << '\n';
    std::cout << "  type_tag(1)=" << type_tag(1)
              << " type_tag(1.0)=" << type_tag(1.0) << '\n';
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 29: constexpr / consteval / constinit\n";
    std::cout << "  - Write a constexpr function and prove it with static_assert.\n";
    std::cout << "  - Build a compile-time table and index it.\n";
    std::cout << "  - Use if constexpr to branch on a type trait.\n";

    // TODO: constexpr triangular number; verify at compile time.
    constexpr auto tri = [](int k) constexpr {
        int s = 0; for (int i = 1; i <= k; ++i) s += i; return s;
    };
    static_assert(tri(5) == 15);
    std::cout << "    triangular(5)=" << tri(5) << '\n';

    // TODO: build a compile-time factorial table for 0..5.
    constexpr auto fact_table = [] {
        std::array<std::uint64_t, 6> t{};
        t[0] = 1;
        for (std::size_t i = 1; i < t.size(); ++i) t[i] = t[i - 1] * i;
        return t;
    }();
    static_assert(fact_table[5] == 120);
    std::cout << "    5! from table=" << fact_table[5] << '\n';

    // Use a constexpr result where a constant is REQUIRED (array bound):
    std::array<int, curriculum::make_squares()[3]> nine_slots{};  // 3*3 = 9
    std::cout << "    array sized by constexpr result: " << nine_slots.size() << '\n';
}

int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_constexpr();
    return 0;
}
