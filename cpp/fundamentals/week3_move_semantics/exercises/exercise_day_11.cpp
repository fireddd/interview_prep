#include <cassert>
#include <cstdio>
#include <string>
#include <type_traits>
#include <utility>

/*
Exercise - Day 11: Value Categories
===================================

Task:
    Implement the three overloads of classify() so that each returns the value
    category its argument bound to: "lvalue", "const lvalue", or "rvalue".
    The stubs below compile but return the wrong thing -- tests() will abort
    until you fix them. Do not peek at solutions/solution_day_11.cpp first.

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
std::string classify(int&) {
    // TODO(you): an unqualified lvalue bound here -- return "lvalue".
    return {};
}
std::string classify(const int&) {
    // TODO(you): a const lvalue bound here -- return "const lvalue".
    return {};
}
std::string classify(int&&) {
    // TODO(you): an rvalue bound here -- return "rvalue".
    return {};
}

}  // namespace practice


static void tests() {
    int a = 10;
    const int b = 20;

    // Value-category routing: the correct overload must be selected AND report
    // its category. A stub that returns "" (or the wrong string) fails here.
    assert(practice::classify(a) == "lvalue");
    assert(practice::classify(b) == "const lvalue");
    assert(practice::classify(std::move(a)) == "rvalue");
    assert(practice::classify(a + 1) == "rvalue");   // a + 1 is a prvalue

    // A named rvalue reference is itself an lvalue expression.
    int&& r = std::move(a);
    assert(practice::classify(r) == "lvalue");
    assert(practice::classify(std::move(r)) == "rvalue");

    // decltype rules (compile-time facts, documented as static_asserts).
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
