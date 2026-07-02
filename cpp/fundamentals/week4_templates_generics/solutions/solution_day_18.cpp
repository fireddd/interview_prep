#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <string>
#include <type_traits>
#include <utility>

/*
Solution - Day 18: SFINAE, enable_if, if constexpr
==================================================

Reference implementation. Compile & run:
    clang++ -std=c++20 -Wall -Wextra solution_day_18.cpp -o sol && ./sol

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

// (a) Two disjoint enable_if overloads.
template <typename T>
std::enable_if_t<std::is_arithmetic_v<T>, std::string> to_text(const T& v) {
    return std::to_string(v);
}
template <typename T>
std::enable_if_t<!std::is_arithmetic_v<T>, std::string> to_text(const T&) {
    return "<obj>";
}

// (b) Detection trait for a .size() member.
template <typename, typename = std::void_t<>>
struct has_size : std::false_type {};
template <typename T>
struct has_size<T, std::void_t<decltype(std::declval<const T&>().size())>>
    : std::true_type {};
template <typename T>
inline constexpr bool has_size_v = has_size<T>::value;

// (c) One function, compile-time routed with if constexpr.
template <typename T>
std::size_t byte_len(const T& v) {
    if constexpr (has_size_v<T>) {
        return v.size();
    } else if constexpr (std::is_trivially_copyable_v<T>) {
        return sizeof(T);
    } else {
        return 0;
    }
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // (a) to_text overload routing.
    assert(to_text(42) == "42");
    assert(to_text(3.5) == "3.500000");
    assert(to_text(std::string{"x"}) == "<obj>");

    // (b) has_size detection idiom.
    static_assert(has_size_v<std::string>);
    static_assert(!has_size_v<int>);
    const bool str_has_size = has_size_v<std::string>;
    const bool int_has_size = has_size_v<int>;
    assert(str_has_size == true);
    assert(int_has_size == false);

    // (c) byte_len routing.
    assert(byte_len(std::string{"hi"}) == 2);
    assert(byte_len(std::int32_t{}) == 4);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
