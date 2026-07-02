#include <cassert>
#include <cstdio>
#include <memory>
#include <string>
#include <utility>

/*
Exercise - Day 14: Perfect Forwarding
=====================================

Task:
    Implement relay() and factory() so both preserve the caller's value category.
      * relay(x): forward x to consume() so an lvalue stays an lvalue and an
        rvalue stays an rvalue (hint: std::forward<T>).
      * factory<T>(args...): forward the whole pack into make_unique so each
        argument keeps its category.
    consume()'s overloads and Record report which category actually arrived, so
    the copy/lvalue-losing stubs below will abort until you forward correctly.

Quiz:
Q1: When is `T&&` a forwarding reference rather than an rvalue reference?
A1: only when T is a deduced template parameter of that same function; a concrete
    type like Widget&& is a plain rvalue reference.

Q2: What does T deduce to for an lvalue argument vs an rvalue argument?
A2: lvalue -> T = U& (then U& && collapses to U&); rvalue -> T = U (parameter U&&).

Q3: Why use std::forward<T> instead of std::move inside a generic wrapper?
A3: std::forward casts to rvalue only when T is a non-reference (rvalue caller),
    preserving the category; std::move always casts to rvalue and would wrongly
    move lvalue arguments the caller still owns.
*/


namespace practice {

std::string consume(int&)       { return "lvalue"; }
std::string consume(const int&) { return "const lvalue"; }
std::string consume(int&&)      { return "rvalue"; }

// TODO(you): forward x preserving its value category (hint: std::forward<T>).
// This stub passes x by name, so everything looks like an lvalue -- wrong.
template <class T>
std::string relay(T&& x) {
    return consume(x);
}

// A record type that reports which constructor a factory forwarded into.
struct Record {
    std::string how;
    Record(const std::string&) : how("copied") {}
    Record(std::string&&)      : how("moved") {}
};

// TODO(you): forward the pack into make_unique preserving each category.
// This stub drops std::forward, so rvalue args arrive as lvalues -- wrong.
template <class T, class... Args>
std::unique_ptr<T> factory(Args&&... args) {
    return std::make_unique<T>(args...);
}

}  // namespace practice


static void tests() {
    // relay must preserve each caller value category.
    int lv = 5;
    const int cv = 7;
    assert(practice::relay(lv) == "lvalue");
    assert(practice::relay(cv) == "const lvalue");
    assert(practice::relay(9) == "rvalue");
    assert(practice::relay(std::move(lv)) == "rvalue");

    // factory must forward, so an lvalue copies and an rvalue moves.
    std::string name = "x";
    auto a = practice::factory<practice::Record>(name);              // lvalue -> copy
    auto b = practice::factory<practice::Record>(std::string("y"));  // rvalue -> move
    assert(a->how == "copied");
    assert(b->how == "moved");   // fails if factory forgot std::forward
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
