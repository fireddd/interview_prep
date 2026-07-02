#include <cassert>
#include <cstdio>
#include <memory>
#include <string>
#include <utility>

/*
Solution - Day 14: Perfect Forwarding
=====================================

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

template <class T>
std::string relay(T&& x) {
    return consume(std::forward<T>(x));
}

struct Record {
    std::string how;
    Record(const std::string&) : how("copied") {}
    Record(std::string&&)      : how("moved") {}
};

template <class T, class... Args>
std::unique_ptr<T> factory(Args&&... args) {
    return std::make_unique<T>(std::forward<Args>(args)...);
}

}  // namespace practice


static void tests() {
    int lv = 5;
    const int cv = 7;
    assert(practice::relay(lv) == "lvalue");
    assert(practice::relay(cv) == "const lvalue");
    assert(practice::relay(9) == "rvalue");
    assert(practice::relay(std::move(lv)) == "rvalue");

    std::string name = "x";
    auto a = practice::factory<practice::Record>(name);
    auto b = practice::factory<practice::Record>(std::string("y"));
    assert(a->how == "copied");
    assert(b->how == "moved");
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
