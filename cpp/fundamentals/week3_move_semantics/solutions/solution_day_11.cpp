#include <cassert>
#include <cstdio>
#include <string>
#include <type_traits>
#include <utility>

/*
Solution - Day 11: Value Categories
===================================

Quiz:
Q1: What are the two axes that define the three primary value categories?
A1: has-identity (glvalue) and can-be-moved-from (rvalue); lvalue = id/not-movable,
    xvalue = id/movable, prvalue = no-id/movable.

Q2: Is a named rvalue-reference parameter `int&& r` an lvalue or an rvalue?
A2: an lvalue -- it has a name, so you must std::move it again to forward it on
    as an rvalue.

Q3: What is the difference between decltype(x) and decltype((x)) for a local int x?
A3: decltype(x) is int (the declared type); decltype((x)) is int& because (x) is
    an lvalue expression and the parenthesized rule adds an lvalue reference.
*/


namespace practice {

// Overloaded classifier: report which category the argument bound to.
std::string classify(int&)       { return "lvalue"; }
std::string classify(const int&) { return "const lvalue"; }
std::string classify(int&&)      { return "rvalue"; }

}  // namespace practice


static void tests() {
    int a = 10;
    const int b = 20;

    assert(practice::classify(a) == "lvalue");
    assert(practice::classify(b) == "const lvalue");
    assert(practice::classify(std::move(a)) == "rvalue");
    assert(practice::classify(a + 1) == "rvalue");   // a + 1 is a prvalue

    int&& r = std::move(a);
    assert(practice::classify(r) == "lvalue");
    assert(practice::classify(std::move(r)) == "rvalue");

    static_assert(std::is_same_v<decltype(a), int>);
    static_assert(std::is_same_v<decltype((a)), int&>);
    static_assert(std::is_same_v<decltype((std::move(a))), int&&>);
    static_assert(std::is_same_v<decltype((a + 1)), int>);
}


int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
