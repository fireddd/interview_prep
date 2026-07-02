#include <iostream>
#include <memory>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 14: Perfect Forwarding
=====================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: When is `T&&` a forwarding reference rather than an rvalue reference?
A1: only when T is a deduced template parameter of that same function; a concrete
    type like Widget&& is a plain rvalue reference

Q2: What does T deduce to for an lvalue argument vs an rvalue argument?
A2: lvalue -> T = U& (then U& && collapses to U&); rvalue -> T = U (parameter U&&)

Q3: Why use std::forward<T> instead of std::move inside a generic wrapper?
A3: std::forward casts to rvalue only when T is a non-reference (rvalue caller),
    preserving the category; std::move always casts to rvalue and would wrongly
    move lvalue arguments the caller still owns
*/


namespace curriculum {

std::string consume(int&)       { return "lvalue"; }
std::string consume(const int&) { return "const lvalue"; }
std::string consume(int&&)      { return "rvalue"; }

template <class T>
std::string wrap_forward(T&& x) { return consume(std::forward<T>(x)); }

void solution_demo() {
    std::cout << "Reference solution: forwarding preserves value category\n";
    int lv = 1;
    const int cv = 2;
    std::cout << "  lvalue -> " << wrap_forward(lv) << '\n';
    std::cout << "  const  -> " << wrap_forward(cv) << '\n';
    std::cout << "  rvalue -> " << wrap_forward(42) << '\n';
}

}  // namespace curriculum


// TODO: implement my_forward-based wrapper. Complete relay() so it forwards its
// argument to consume() while preserving the caller's value category. Do NOT
// use std::move here.
namespace practice {

using curriculum::consume;

template <class T>
std::string relay(T&& x) {
    // TODO: forward x preserving its category (hint: std::forward<T>).
    return consume(std::forward<T>(x));
}

// A record type to prove a factory forwards into the right constructor.
struct Record {
    std::string how;
    Record(const std::string&) : how("copied") {}
    Record(std::string&&)      : how("moved") {}
};

template <class T, class... Args>
std::unique_ptr<T> factory(Args&&... args) {
    // TODO: forward the pack into make_unique preserving each category.
    return std::make_unique<T>(std::forward<Args>(args)...);
}

}  // namespace practice


void todo_practice() {
    std::cout << "TODO practice for Day 14: Perfect Forwarding\n";
    int lv = 5;
    if (practice::relay(lv) != "lvalue")
        std::cout << "  [ ] relay mis-forwarded an lvalue\n";
    if (practice::relay(9) != "rvalue")
        std::cout << "  [ ] relay mis-forwarded an rvalue\n";

    std::string name = "x";
    auto a = practice::factory<practice::Record>(name);              // copy
    auto b = practice::factory<practice::Record>(std::string("y"));  // move
    if (a->how != "copied")
        std::cout << "  [ ] factory should copy an lvalue argument\n";
    if (b->how != "moved")
        std::cout << "  [ ] factory should move an rvalue argument\n";

    std::cout << "  - Replace std::forward with std::move and observe the lvalue break.\n";
}


int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_demo();
    return 0;
}
