#include <cassert>
#include <concepts>
#include <cstddef>
#include <cstdio>
#include <iostream>
#include <string>
#include <vector>

/*
Solution - Day 19: Concepts and Constraints
===========================================

Reference implementation. Compile & run:
    clang++ -std=c++20 -Wall -Wextra solution_day_19.cpp -o sol && ./sol

Quiz:
Q1: What does a requires-expression evaluate to?
A1: A compile-time bool. It performs no runtime work; it only checks validity.

Q2: How does the compiler order two viable constrained overloads?
A2: By subsumption -- the more-constrained overload is preferred; if neither
    subsumes the other and both match, the call is ambiguous.

Q3: What is the difference between `requires C<T>` and `requires { ... }`?
A3: The first is a requires-clause naming a constraint; the second is a
    requires-expression that yields a bool from a set of requirements.

*/


namespace curriculum {

// (a) Printable: streaming to std::cout must be a valid expression.
template <typename T>
concept Printable = requires(std::ostream& os, const T& t) {
    { os << t } -> std::same_as<std::ostream&>;
};

// (b) Container: iterable with a size() convertible to std::size_t.
template <typename T>
concept Container = requires(const T& c) {
    c.begin();
    c.end();
    { c.size() } -> std::convertible_to<std::size_t>;
};

template <Container C>
std::size_t total_size(const C& c) {
    return c.size();
}

// (c) Subsumption demo: constrained overload beats the unconstrained fallback.
template <typename T>
std::string describe(const T&) {
    return "opaque";
}
template <Printable T>
std::string describe(const T&) {  // more constrained -> preferred when Printable
    return "printable";
}

}  // namespace curriculum


static void tests() {
    using namespace curriculum;

    // (a) Printable concept value.
    static_assert(Printable<int>);
    static_assert(!Printable<std::vector<int>>);
    const bool int_printable = Printable<int>;
    const bool vec_printable = Printable<std::vector<int>>;
    assert(int_printable == true);
    assert(vec_printable == false);

    // (b) constrained total_size over a Container.
    std::vector<int> v{1, 2, 3, 4, 5};
    assert(total_size(v) == 5);

    // (c) subsumption picks the more-constrained overload.
    struct Opaque {};
    assert(describe(42) == "printable");
    assert(describe(Opaque{}) == "opaque");
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
