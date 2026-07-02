#include <iostream>
#include <map>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 17: Deduction, auto, decltype(auto)
==================================================

Instructions:
    1. Predict the deduced types in the quiz before running.
    2. Compile directly:  g++ -std=c++20 -pthread exercise_day_17.cpp

Problem:
    (a) Write `apply_twice(f, x)` that calls f(f(x)) using perfect forwarding of
        both f and x, returning with decltype(auto) so a reference result is
        preserved.
    (b) Write a `min_ref(a, b)` that returns a reference to the smaller of two
        lvalues (so the caller can mutate the winner).
    (c) Demonstrate that `auto` copies while `decltype(auto)` can alias.

Quiz:
Q1: Given `int x; auto a = x; a` -- what is decltype(a)?
A1: int. auto drops references and top-level const; a is an independent copy.

Q2: `int x; decltype((x)) r = x;` -- what is the type of r?
A2: int& -- decltype of a parenthesized lvalue expression yields an lvalue ref.

Q3: In `template<class T> void f(T&& p)`, calling f(lvalue_int) deduces T = ?
A3: int& -- a forwarding reference deduces an lvalue reference for lvalues; then
    reference collapsing makes the parameter int&.

*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// (a) Forward both callable and argument; propagate the exact return category.
template <typename F, typename X>
decltype(auto) apply_twice(F&& f, X&& x) {
    return std::forward<F>(f)(std::forward<F>(f)(std::forward<X>(x)));
}

// (b) Return an lvalue reference to the smaller element so the caller can write.
template <typename T>
T& min_ref(T& a, T& b) {
    return (b < a) ? b : a;
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 17:\n";
    std::cout << "  - Change apply_twice's return to auto and observe the lost reference.\n";
    std::cout << "  - Write a trait print that reports value/lvalue-ref/rvalue-ref for a param.\n";
    std::cout << "  - Show decltype(auto) on a map operator[] returns a writable reference.\n";
}

void solution_demo() {
    using namespace curriculum;
    std::cout << "\nReference solution demo:\n";
    print_topics({
        "perfect forwarding of a callable and an argument",
        "decltype(auto) preserves a returned reference",
        "returning an lvalue reference from a generic function",
        "auto copies vs decltype(auto) aliases"
    });

    auto inc = [](int v) { return v + 1; };
    std::cout << "  apply_twice(inc, 40) = " << apply_twice(inc, 40) << '\n';

    int a = 9, b = 4;
    min_ref(a, b) = 100;  // rewrites b, the smaller one
    std::cout << "  after min_ref(a,b)=100 -> a=" << a << " b=" << b << '\n';

    // auto copies; decltype(auto) can alias a container element.
    std::map<std::string, int> reg{{"k", 1}};
    auto copy = reg["k"];          // int copy
    copy += 50;                    // does not affect the map
    decltype(auto) alias = reg["k"];  // int& alias
    alias += 7;                    // mutates the map
    std::cout << "  auto copy did not change map: reg[k]=" << reg["k"]
              << " (alias +7 applied)\n";
}

int main() {
    todo_practice();
    solution_demo();
    return 0;
}
