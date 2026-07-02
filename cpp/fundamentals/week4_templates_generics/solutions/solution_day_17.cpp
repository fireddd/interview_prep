#include <cassert>
#include <cstdio>
#include <map>
#include <string>
#include <utility>

/*
Solution - Day 17: Deduction, auto, decltype(auto)
==================================================

Reference implementation. Compile & run:
    clang++ -std=c++20 -Wall -Wextra solution_day_17.cpp -o sol && ./sol

Quiz:
Q1: Given `int x; auto a = x;` -- what is decltype(a)?
A1: int. auto drops references and top-level const; a is an independent copy.

Q2: `int x; decltype((x)) r = x;` -- what is the type of r?
A2: int& -- decltype of a parenthesized lvalue expression yields an lvalue ref.

Q3: In `template<class T> void f(T&& p)`, calling f(lvalue_int) deduces T = ?
A3: int& -- a forwarding reference deduces an lvalue reference for lvalues; then
    reference collapsing makes the parameter int&.

*/


namespace curriculum {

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


static void tests() {
    using namespace curriculum;

    // (a) apply_twice runs f twice.
    auto inc = [](int v) { return v + 1; };
    const int twice = apply_twice(inc, 40);
    assert(twice == 42);

    // (b) min_ref returns a writable reference to the smaller lvalue.
    int a = 9, b = 4;
    min_ref(a, b) = 100;  // rewrites b (the smaller one)
    assert(b == 100);
    assert(a == 9);

    // (c) auto copies; decltype(auto) aliases a container element.
    std::map<std::string, int> reg{{"k", 1}};
    auto copy = reg["k"];  // int copy
    copy += 50;            // does NOT affect the map
    assert(copy == 51);
    assert(reg["k"] == 1);
    decltype(auto) alias = reg["k"];  // int& alias
    alias += 7;                       // mutates the map through the reference
    assert(reg["k"] == 8);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
