#include <iostream>
#include <memory>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 14: Perfect Forwarding
==========================

Perfect forwarding lets a generic wrapper pass its arguments to an inner
callable while preserving each argument's exact value category and cv-
qualification -- so lvalues stay lvalues, rvalues stay rvalues, and no extra
copy is introduced. It is the machinery behind std::make_unique, emplace_back,
std::function, and every thin HFT wrapper (timers, retry loops, dispatchers)
that must not add overhead to the thing it wraps.

The whole mechanism is two rules working together: template argument deduction
for a forwarding reference `T&&`, and reference collapsing.

Topics Covered:
    1. forwarding (universal) references: T&& in a deduced context
    2. reference collapsing: & & -> &, & && -> &, && & -> &, && && -> &&
    3. how deduction encodes the caller's category into T
    4. std::forward<T> as a conditional cast that restores the category
    5. why std::move here would be wrong (it always casts to rvalue)
    6. variadic perfect forwarding for factory functions
    7. forwarding reference vs a true rvalue reference (deduction is the tell)

Expert checkpoints:
    - State what T deduces to for an lvalue vs an rvalue argument.
    - Walk the reference-collapsing table that makes forwarding work.
    - Explain why std::forward preserves category but std::move destroys it.
    - Distinguish `template<class T> f(T&&)` from `void f(Widget&&)`.
*/


namespace curriculum {

// A sink with three overloads so we can observe which category actually arrived.
std::string consume(int&)        { return "lvalue"; }
std::string consume(const int&)  { return "const lvalue"; }
std::string consume(int&&)       { return "rvalue"; }

// WRONG wrapper: takes by const ref, so it always forwards a const lvalue and
// can never route to the rvalue overload -- moves are lost.
std::string wrap_const_ref(const int& x) { return consume(x); }

// WRONG wrapper: std::move unconditionally casts to rvalue, so even lvalue
// arguments are (dangerously) forwarded as rvalues.
template <class T>
std::string wrap_with_move(T&& x) { return consume(std::move(x)); }

// CORRECT wrapper: forwarding reference + std::forward preserves the category.
template <class T>
std::string wrap_forward(T&& x) { return consume(std::forward<T>(x)); }

void demo_forwarding_reference_deduction() {
    std::cout << "Demo: what T deduces to through a forwarding reference\n";
    int lv = 1;
    // Passing an lvalue: T deduces to int&, and int& && collapses to int&.
    // Passing an rvalue: T deduces to int, and the parameter is int&&.
    std::cout << "  lvalue arg  -> forwarded as " << wrap_forward(lv) << '\n';
    // Passing an rvalue: T = int (no ref), parameter is int&&.
    std::cout << "  rvalue arg  -> forwarded as " << wrap_forward(42) << '\n';
    const int ci = 7;
    std::cout << "  const arg   -> forwarded as " << wrap_forward(ci) << '\n';
}

void demo_move_breaks_forwarding() {
    std::cout << "Demo: std::move in a wrapper mis-forwards lvalues as rvalues\n";
    int lv = 5;
    // std::move always yields an rvalue -> the lvalue is forwarded as rvalue.
    std::cout << "  wrap_with_move(lvalue) -> " << wrap_with_move(lv)
              << "  (WRONG: caller still owns lv, but it was moved-from)\n";
    std::cout << "  wrap_forward(lvalue)   -> " << wrap_forward(lv)
              << "  (correct: lvalue stays an lvalue)\n";
}

void demo_const_ref_loses_moves() {
    std::cout << "Demo: a const& wrapper cannot preserve rvalue-ness\n";
    std::cout << "  wrap_const_ref(rvalue) -> " << wrap_const_ref(99)
              << "  (rvalue collapsed to const lvalue -> extra copies downstream)\n";
    std::cout << "  wrap_forward(rvalue)   -> " << wrap_forward(99)
              << "  (rvalue preserved)\n";
}

// A type that records how it was constructed, to prove a factory forwards
// perfectly into the constructor.
struct Recorder {
    std::string how;
    Recorder(const std::string&) : how("copied-from-lvalue") {}
    Recorder(std::string&&)      : how("moved-from-rvalue") {}
};

// Variadic perfect-forwarding factory, the shape of std::make_unique.
template <class T, class... Args>
std::unique_ptr<T> factory(Args&&... args) {
    return std::make_unique<T>(std::forward<Args>(args)...);
}

void demo_variadic_factory() {
    std::cout << "Demo: variadic perfect forwarding into a constructor\n";
    std::string name = "lvalue-name";
    auto a = factory<Recorder>(name);              // lvalue -> copy ctor
    auto b = factory<Recorder>(std::string("tmp")); // rvalue -> move ctor
    std::cout << "  from lvalue: " << a->how << '\n';
    std::cout << "  from rvalue: " << b->how << '\n';
}

void demo_reference_collapsing_table() {
    std::cout << "Demo: the reference-collapsing rule (only && && stays &&)\n";
    using L = int&;
    using R = int&&;
    // T&  &   -> T&      T&  &&  -> T&
    // T&& &   -> T&      T&& &&  -> T&&
    static_assert(std::is_same_v<L&,  int&>);
    static_assert(std::is_same_v<L&&, int&>);
    static_assert(std::is_same_v<R&,  int&>);
    static_assert(std::is_same_v<R&&, int&&>);
    std::cout << "  &&&&=&&, everything else collapses to &  [static_asserts passed]\n";
}

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) std::cout << "  - " << topic << '\n';
    std::cout << '\n';
}

void print_takeaways() {
    std::cout << "\nKEY TAKEAWAYS\n";
    std::cout << std::string(72, '-') << "\n";
    std::cout << "  - A forwarding reference is T&& ONLY when T is deduced;"
                 " Widget&& (concrete type) is a plain rvalue reference.\n";
    std::cout << "  - Deduction encodes the category: lvalue -> T=U&, rvalue ->"
                 " T=U; reference collapsing then yields the right parameter type.\n";
    std::cout << "  - std::forward<T> casts to rvalue only when T is non-reference,"
                 " so it restores the caller's exact category; std::move never does.\n";
    std::cout << "  - Use forwarding for generic wrappers/factories (make_unique,"
                 " emplace_back); it adds zero copies to what it wraps.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 14: Perfect Forwarding\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "forwarding (universal) references: deduced T&&",
        "reference collapsing rules",
        "deduction encodes the caller's value category",
        "std::forward as a conditional cast",
        "why std::move would break forwarding",
        "variadic perfect-forwarding factories"
    });
    curriculum::demo_forwarding_reference_deduction();
    curriculum::demo_move_breaks_forwarding();
    curriculum::demo_const_ref_loses_moves();
    curriculum::demo_variadic_factory();
    curriculum::demo_reference_collapsing_table();
    curriculum::print_takeaways();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: std::forward — conditionally casts a forwarding reference
//   back to its original value category
//   https://en.cppreference.com/w/cpp/utility/forward
// - cppreference: Template argument deduction — how forwarding references
//   (T&&) deduce and reference-collapse
//   https://en.cppreference.com/w/cpp/language/template_argument_deduction
// - Scott Meyers, Effective Modern C++, Items 24-25 — distinguish universal
//   references from rvalue references, and use std::forward on them
// =============================================================================
