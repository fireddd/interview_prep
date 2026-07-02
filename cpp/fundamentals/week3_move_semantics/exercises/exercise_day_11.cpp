#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Exercise - Day 11: Value Categories
===================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

Quiz:
Q1: What are the two axes that define the three primary value categories?
A1: has-identity (glvalue) and can-be-moved-from (rvalue); lvalue=id/not-movable,
    xvalue=id/movable, prvalue=no-id/movable

Q2: Is a named rvalue-reference parameter `int&& r` an lvalue or an rvalue?
A2: an lvalue -- it has a name, so you must std::move it again to forward as rvalue

Q3: What is the difference between decltype(x) and decltype((x)) for a local int x?
A3: decltype(x) is int (the declared type); decltype((x)) is int& because (x) is
    an lvalue expression and the parenthesized rule adds a reference
*/


namespace curriculum {

// Overloaded classifier: return which category the argument bound to.
std::string classify(int&)       { return "lvalue"; }
std::string classify(const int&) { return "const lvalue"; }
std::string classify(int&&)      { return "rvalue"; }

void solution_demo() {
    std::cout << "Reference solution: classify a range of expressions\n";
    int x = 3;
    const int cx = 4;
    std::cout << "  x            -> " << classify(x) << '\n';
    std::cout << "  cx           -> " << classify(cx) << '\n';
    std::cout << "  x + 1        -> " << classify(x + 1) << '\n';
    std::cout << "  std::move(x) -> " << classify(std::move(x)) << '\n';

    // decltype rules
    static_assert(std::is_same_v<decltype(x), int>);
    static_assert(std::is_same_v<decltype((x)), int&>);
    static_assert(std::is_same_v<decltype((std::move(x))), int&&>);
    static_assert(std::is_same_v<decltype((x + 1)), int>);
    std::cout << "  decltype rules verified via static_assert\n";
}

}  // namespace curriculum


// TODO: implement classify_value(x) returning the string "lvalue",
// "const lvalue", or "rvalue" for its argument, then verify with the asserts
// in todo_practice(). Hint: mirror curriculum::classify's three overloads.
namespace practice {

std::string classify_value(int& /*x*/)       { /* TODO */ return "lvalue"; }
std::string classify_value(const int& /*x*/) { /* TODO */ return "const lvalue"; }
std::string classify_value(int&& /*x*/)      { /* TODO */ return "rvalue"; }

}  // namespace practice


void todo_practice() {
    std::cout << "TODO practice for Day 11: Value Categories\n";
    int a = 10;
    const int b = 20;
    // Fill in classify_value so these hold:
    if (practice::classify_value(a) != "lvalue")
        std::cout << "  [ ] lvalue case not yet correct\n";
    if (practice::classify_value(b) != "const lvalue")
        std::cout << "  [ ] const lvalue case not yet correct\n";
    if (practice::classify_value(std::move(a)) != "rvalue")
        std::cout << "  [ ] rvalue case not yet correct\n";
    std::cout << "  - Also predict decltype((a)) and decltype(a) before checking.\n";
}


int main() {
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    curriculum::solution_demo();
    return 0;
}
