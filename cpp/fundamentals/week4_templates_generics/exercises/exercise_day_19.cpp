#include <cassert>
#include <cstddef>
#include <cstdio>
#include <iostream>
#include <string>
#include <vector>

/*
Exercise - Day 19: Concepts and Constraints
===========================================

Instructions:
    1. Answer the quiz, then implement every TODO(you). The file compiles as
       given but ABORTS on an assertion until the stubs are filled in.
    2. Compile & run:  clang++ -std=c++20 -Wall -Wextra exercise_day_19.cpp -o ex && ./ex

Problem:
    (a) Define a concept `Printable<T>` = "std::cout << t is valid".
    (b) Define a concept `Container<T>` requiring begin(), end(), and a size()
        convertible to std::size_t; write a constrained `total_size` over it.
    (c) Show subsumption: a `describe(T)` fallback plus a more-constrained
        `describe(Printable)` overload, and confirm the constrained one wins.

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
// TODO(you): replace `false` with a requires-expression that checks
//            { os << t } -> std::same_as<std::ostream&>.
template <typename T>
concept Printable = false;  // wrong: nothing is printable yet

// (b) Container: iterable with a size() convertible to std::size_t.
// TODO(you): replace `true` with a requires-expression that checks c.begin(),
//            c.end(), and { c.size() } -> std::convertible_to<std::size_t>.
//            (Keeping it `true` for now lets the rest of this file still compile.)
template <typename T>
concept Container = true;  // wrong: accepts everything

template <Container C>
std::size_t total_size(const C& c) {
    // TODO(you): return c.size().
    (void)c;
    return 0;  // wrong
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
    const bool int_printable = Printable<int>;
    const bool vec_printable = Printable<std::vector<int>>;
    assert(int_printable == true);    // fails until you write the requires-expr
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
