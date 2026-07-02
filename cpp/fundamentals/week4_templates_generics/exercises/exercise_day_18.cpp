#include <cstdint>
#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 18: SFINAE, enable_if, if constexpr
==================================================

Instructions:
    1. Work the quiz, then read solution_demo().
    2. Compile directly:  g++ -std=c++20 -pthread exercise_day_18.cpp

Problem:
    (a) Write two `to_text(x)` overloads gated with enable_if: one for arithmetic
        types (uses std::to_string), one for everything else (returns "<obj>").
    (b) Build a detection trait `has_size_v<T>` using decltype + void_t.
    (c) Write one `byte_len(x)` using if constexpr that returns sizeof for
        trivially copyable types and .size() for types that have it.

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

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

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


void todo_practice() {
    std::cout << "TODO practice for Day 18:\n";
    std::cout << "  - Add a has_reserve detection trait and gate a reserve() call on it.\n";
    std::cout << "  - Replace the enable_if overloads with a single if constexpr version.\n";
    std::cout << "  - Prove the untaken if constexpr branch is never instantiated.\n";
}

void solution_demo() {
    using namespace curriculum;
    std::cout << "\nReference solution demo:\n";
    print_topics({
        "disjoint enable_if overloads",
        "detection idiom with void_t",
        "if constexpr compile-time routing",
        "trivially-copyable fast path"
    });

    std::cout << "  to_text(42)          = " << to_text(42) << '\n';
    std::cout << "  to_text(3.5)         = " << to_text(3.5) << '\n';
    std::cout << "  to_text(std::string) = " << to_text(std::string{"x"}) << '\n';

    std::cout << "  has_size_v<std::string> = " << has_size_v<std::string> << '\n';
    std::cout << "  has_size_v<int>         = " << has_size_v<int> << '\n';

    std::cout << "  byte_len(std::string(hi)) = " << byte_len(std::string{"hi"}) << '\n';
    std::cout << "  byte_len(std::int32_t{})  = " << byte_len(std::int32_t{}) << '\n';
}

int main() {
    todo_practice();
    solution_demo();
    return 0;
}
