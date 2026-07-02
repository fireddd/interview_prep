#include <concepts>
#include <cstdint>
#include <iostream>
#include <string>
#include <type_traits>
#include <vector>

/*
Exercise - Day 19: Concepts and Constraints
===========================================

Instructions:
    1. Answer the quiz, then read solution_demo().
    2. Compile directly:  g++ -std=c++20 -pthread exercise_day_19.cpp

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

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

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


void todo_practice() {
    std::cout << "TODO practice for Day 19:\n";
    std::cout << "  - Add a Numeric concept and constrain an average() over a Container.\n";
    std::cout << "  - Break Container (remove size()) and read the one-line error.\n";
    std::cout << "  - Add a third describe overload and trigger an ambiguity, then fix it.\n";
}

void solution_demo() {
    using namespace curriculum;
    std::cout << "\nReference solution demo:\n";
    print_topics({
        "Printable concept via a requires-expression",
        "Container concept with a compound requirement",
        "constrained function over a Container",
        "subsumption picks the more-constrained overload"
    });

    std::cout << "  Printable<int>            = " << Printable<int> << '\n';
    std::cout << "  Printable<std::vector<int>> = " << Printable<std::vector<int>> << '\n';

    std::vector<int> v{1, 2, 3, 4, 5};
    std::cout << "  total_size(vector{5}) = " << total_size(v) << '\n';

    struct Opaque {};
    std::cout << "  describe(42)     = " << describe(42) << '\n';
    std::cout << "  describe(Opaque) = " << describe(Opaque{}) << '\n';
}

int main() {
    todo_practice();
    solution_demo();
    return 0;
}
