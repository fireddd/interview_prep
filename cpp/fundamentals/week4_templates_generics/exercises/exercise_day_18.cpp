#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>
#include <type_traits>
#include <utility>

/*
Exercise - Day 18: SFINAE, enable_if, if constexpr
==================================================

Instructions:
    1. Work the quiz, then implement every TODO(you). The file compiles as given
       but ABORTS on an assertion until the stubs are filled in.
    2. Compile & run:  clang++ -std=c++20 -Wall -Wextra exercise_day_18.cpp -o ex && ./ex

Problem:
    (a) Write two `to_text(x)` overloads gated with enable_if: one for arithmetic
        types (uses std::to_string), one for everything else (returns "<obj>").
    (b) Build a detection trait `has_size_v<T>` using decltype + void_t.
    (c) Write one `byte_len(x)` using if constexpr that returns .size() for types
        that have it and sizeof for trivially copyable types.

Quiz:
Q1: What does SFINAE stand for and where does it apply?
A1: Substitution Failure Is Not An Error -- only failures in the immediate context
    of a template's signature remove the candidate; errors in the body hard-fail.

Q2: Why must the two enable_if overloads have disjoint conditions?
A2: If both are enabled for the same type, the call is ambiguous / ill-formed.

Q3: What does if constexpr do to the branch not taken?
A3: It is not instantiated for that T, so it may reference members that only exist
    in the taken branch.

*/


namespace curriculum {

// (a) Two disjoint enable_if overloads. Signatures are fixed; fill the bodies.
template <typename T>
std::enable_if_t<std::is_arithmetic_v<T>, std::string> to_text(const T& v) {
    // TODO(you): return std::to_string(v).
    (void)v;
    return "?";  // wrong
}
template <typename T>
std::enable_if_t<!std::is_arithmetic_v<T>, std::string> to_text(const T&) {
    // TODO(you): return "<obj>".
    return "?";  // wrong
}

// (b) Detection trait for a .size() member.
template <typename, typename = std::void_t<>>
struct has_size : std::false_type {};
// TODO(you): add the specialization that becomes std::true_type when
//            decltype(std::declval<const T&>().size()) is well-formed, e.g.
//            template <typename T>
//            struct has_size<T, std::void_t<decltype(std::declval<const T&>().size())>>
//                : std::true_type {};
template <typename T>
inline constexpr bool has_size_v = has_size<T>::value;

// (c) One function, compile-time routed with if constexpr.
template <typename T>
std::size_t byte_len(const T& v) {
    // TODO(you): if T has .size(), return v.size(); else if T is trivially
    //            copyable, return sizeof(T); else return 0. Use if constexpr.
    (void)v;
    return 0;  // wrong
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // (a) to_text overload routing.
    assert(to_text(42) == "42");
    assert(to_text(3.5) == "3.500000");
    assert(to_text(std::string{"x"}) == "<obj>");

    // (b) has_size detection idiom.
    const bool str_has_size = has_size_v<std::string>;
    const bool int_has_size = has_size_v<int>;
    assert(str_has_size == true);   // fails until you add the specialization
    assert(int_has_size == false);  // already true in the stub

    // (c) byte_len routing.
    assert(byte_len(std::string{"hi"}) == 2);
    assert(byte_len(std::int32_t{}) == 4);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
