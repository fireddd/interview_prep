#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 11: Value Categories
========================

Move semantics rest entirely on the compiler's classification of every
expression into a value category. If you cannot name the category of an
expression, you cannot predict whether a copy or a move happens, whether an
overload binds to `T&` or `T&&`, or what `decltype` reports. HFT code reviews
routinely ask you to categorize an expression on sight because a mis-read
category is the difference between a zero-cost move and a heap-allocating copy
on a hot path.

Topics Covered:
    1. the two independent axes: has-identity vs is-movable
    2. lvalue, xvalue, prvalue (the three primary categories)
    3. glvalue and rvalue (the two mixed categories)
    4. prvalue materialization into an xvalue (C++17 model)
    5. named rvalue references are lvalues
    6. decltype(expr) vs decltype((expr)) parenthesized rule
    7. which categories bind to T&, const T&, and T&&

Expert checkpoints:
    - Given any expression, state its category from the identity/movable axes.
    - Explain why `std::move(x)` is an xvalue but the parameter `x&&` is an lvalue.
    - Predict the decltype result including the reference-adding parenthesis rule.
    - State which overload (T&, const T&, T&&) a given argument selects and why.
*/


namespace curriculum {

// Overload set that reports which value category an argument bound to.
// This is the canonical way to *observe* categories at runtime.
std::string bind_lvalue(int&)        { return "int& (modifiable lvalue)"; }
std::string bind_const_lvalue(const int&) { return "const int& (any glvalue/rvalue)"; }
std::string bind_rvalue(int&&)       { return "int&& (rvalue)"; }

// A single overloaded name so ordinary overload resolution picks the best match.
std::string classify(int&)        { return "lvalue -> int&"; }
std::string classify(const int&)  { return "const lvalue -> const int&"; }
std::string classify(int&&)       { return "rvalue -> int&&"; }

int global_counter = 0;
int& give_lvalue_ref() { return global_counter; }   // returns an lvalue
int  give_prvalue()    { return 42; }               // returns a prvalue
int&& give_xvalue()    { return std::move(global_counter); } // returns an xvalue

void demo_three_primary_categories() {
    std::cout << "Demo: the three primary categories (lvalue / prvalue / xvalue)\n";
    int x = 10;
    // lvalue: a named object, has identity, cannot be moved from implicitly.
    std::cout << "  x            -> " << classify(x) << '\n';
    // prvalue: a pure computed value with no name, e.g. a literal or `x + 1`.
    std::cout << "  x + 1        -> " << classify(x + 1) << '\n';
    std::cout << "  42           -> " << classify(42) << '\n';
    // xvalue: an 'expiring' glvalue produced by std::move or an rvalue-ref return.
    std::cout << "  std::move(x) -> " << classify(std::move(x)) << '\n';
}

void demo_named_rref_is_lvalue() {
    std::cout << "Demo: a named rvalue reference is itself an lvalue\n";
    auto sink = [](int&& r) {
        // Inside here, `r` has a name -> it is an lvalue expression.
        // So `classify(r)` picks the int& overload, NOT int&&.
        std::cout << "  r      -> " << classify(r) << " (named, so lvalue)\n";
        // To feed it onward as an rvalue you must re-cast with std::move.
        std::cout << "  move(r)-> " << classify(std::move(r)) << '\n';
    };
    sink(7);
}

void demo_functions_return_categories() {
    std::cout << "Demo: value category of function call expressions\n";
    // A function returning T& yields an lvalue.
    std::cout << "  give_lvalue_ref() -> " << classify(give_lvalue_ref()) << '\n';
    // A function returning T (by value) yields a prvalue.
    std::cout << "  give_prvalue()    -> " << classify(give_prvalue()) << '\n';
    // A function returning T&& yields an xvalue.
    std::cout << "  give_xvalue()     -> " << classify(give_xvalue()) << '\n';
}

void demo_decltype_rules() {
    std::cout << "Demo: decltype identity vs the parenthesized reference rule\n";
    int x = 0;
    // decltype(entity): reports the *declared type* of the entity -> int.
    static_assert(std::is_same_v<decltype(x), int>);
    // decltype((expr)) with parentheses: reports a reference based on category.
    //   lvalue  -> T&      xvalue -> T&&      prvalue -> T
    static_assert(std::is_same_v<decltype((x)), int&>);            // x is an lvalue
    static_assert(std::is_same_v<decltype((x + 0)), int>);        // prvalue
    static_assert(std::is_same_v<decltype((std::move(x))), int&&>);// xvalue
    std::cout << "  decltype(x)=int, decltype((x))=int&, "
                 "decltype((move(x)))=int&&  [static_asserts passed]\n";
}

void demo_materialization() {
    std::cout << "Demo: prvalue -> xvalue materialization when a reference binds\n";
    // A prvalue has no identity until it is *materialized* into a temporary
    // object (an xvalue) because a reference must bind to something addressable.
    const std::string& r = std::string("temp");  // prvalue materialized; lifetime extended
    std::cout << "  const ref bound to materialized temporary: \"" << r << "\"\n";
    // Binding a modifiable rvalue-ref works too and is the hook move ctors use.
    std::string&& rr = std::string("movable");
    std::cout << "  rvalue ref bound to: \"" << rr << "\" (rr itself is an lvalue now)\n";
}

void demo_overload_preference() {
    std::cout << "Demo: rvalue arguments prefer T&& over const T&\n";
    int lv = 5;
    // lvalue -> exact match int& if available, else const int&.
    std::cout << "  lvalue arg picks: " << classify(lv) << '\n';
    // rvalue -> prefers int&& over const int& (that preference enables moves).
    std::cout << "  rvalue arg picks: " << classify(std::move(lv)) << '\n';
    const int ci = 9;
    // const lvalue -> only const int& is viable.
    std::cout << "  const lvalue arg picks: " << classify(ci) << '\n';
}

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

void print_takeaways() {
    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  - Two axes: identity (glvalue) and movable (rvalue). lvalue=id,"
                 " not movable; xvalue=id+movable; prvalue=no id, movable.\n";
    std::cout << "  - A named rvalue reference variable is an lvalue; re-apply"
                 " std::move to forward it as an rvalue.\n";
    std::cout << "  - decltype(entity) gives the declared type; decltype((expr))"
                 " adds & for lvalues and && for xvalues.\n";
    std::cout << "  - rvalue arguments prefer T&& over const T&; that preference is"
                 " exactly what routes hot-path temporaries into move code.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 11: Value Categories\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "lvalue / xvalue / prvalue",
        "glvalue and rvalue (mixed categories)",
        "prvalue materialization into an xvalue",
        "named rvalue references are lvalues",
        "decltype identity vs parenthesized rule",
        "overload binding: T&, const T&, T&&"
    });
    curriculum::demo_three_primary_categories();
    curriculum::demo_named_rref_is_lvalue();
    curriculum::demo_functions_return_categories();
    curriculum::demo_decltype_rules();
    curriculum::demo_materialization();
    curriculum::demo_overload_preference();
    curriculum::print_takeaways();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Value categories — the taxonomy of lvalue, xvalue, and
//   prvalue that drives overload resolution and moves
//   https://en.cppreference.com/w/cpp/language/value_category
// - CppCon Back to Basics: Move Semantics part 1 (Klaus Iglberger, 2019) —
//   value categories, rvalue references, and std::move from the ground up
//   https://www.youtube.com/watch?v=St0MNEU5b0o
// =============================================================================
