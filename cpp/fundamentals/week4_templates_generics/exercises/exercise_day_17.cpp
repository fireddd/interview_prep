#include <cassert>
#include <cstdio>
#include <map>
#include <string>
#include <utility>

/*
Exercise - Day 17: Deduction, auto, decltype(auto)
==================================================

Instructions:
    1. Predict the deduced types in the quiz, then implement every TODO(you).
       The file compiles as given but ABORTS on an assertion until fixed.
    2. Compile & run:  clang++ -std=c++20 -Wall -Wextra exercise_day_17.cpp -o ex && ./ex

Problem:
    (a) Write `apply_twice(f, x)` that calls f(f(x)) using perfect forwarding of
        both f and x, returning with decltype(auto) so a reference result is
        preserved.
    (b) Write a `min_ref(a, b)` that returns a reference to the smaller of two
        lvalues (so the caller can mutate the winner).
    (c) Demonstrate that `auto` copies while `decltype(auto)` can alias.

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
    // TODO(you): return f(f(x)) with perfect forwarding of both f and x.
    return std::forward<F>(f)(std::forward<X>(x));  // wrong: applies f only once
}

// (b) Return an lvalue reference to the smaller element so the caller can write.
template <typename T>
T& min_ref(T& a, T& b) {
    // TODO(you): return a reference to whichever of a, b is smaller.
    (void)b;
    return a;  // wrong: always returns a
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
    min_ref(a, b) = 100;  // should rewrite b (the smaller one)
    assert(b == 100);
    assert(a == 9);

    // (c) auto copies; decltype(auto) aliases a container element.
    std::map<std::string, int> reg{{"k", 1}};
    auto copy = reg["k"];  // int copy
    copy += 50;            // must NOT affect the map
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
