#include <cstdint>
#include <iostream>
#include <map>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 17: Template Argument Deduction, auto, and decltype(auto)
=============================================================

Deduction is the machinery that lets you write `max_value(a, b)` instead of
`max_value<int>(a, b)`. The same rules power `auto` variables, lambda
parameters, and range-based for. Getting deduction wrong is the single most
common source of accidental copies and dangling references in modern C++, so an
HFT interviewer will probe whether you know exactly when a type collapses to a
value, an lvalue reference, or an rvalue reference.

Topics Covered:
    1. template argument deduction for by-value, by-reference, and forwarding params
    2. reference collapsing and forwarding (universal) references
    3. `auto` deduction (drops top-level const/ref) vs `decltype`
    4. `decltype(auto)` for perfect return-type propagation
    5. `std::forward` and perfect forwarding
    6. array/function decay in by-value deduction
    7. class template argument deduction (CTAD) and deduction guides

Expert checkpoints:
    - Predict the deduced type for T, T&, and T&& parameters given an lvalue/rvalue.
    - Explain why `auto x = expr;` copies but `decltype(auto) x = expr;` may bind a ref.
    - Explain reference collapsing: T& &&, T&& &, T&& && all reduce to what?
    - State when to return `auto` vs `decltype(auto)` from a generic wrapper.

HFT angle:
    A generic logging/metrics wrapper that forwards arguments to a hot-path
    function must forward, not copy: an accidental `auto` return that strips a
    reference can turn a zero-copy tick handoff into a per-message allocation.
    Perfect forwarding keeps the wrapper truly zero-overhead.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// A tiny compile-time type-name helper so demos can print what was deduced.
template <typename T>
std::string type_category() {
    std::string s;
    if (std::is_lvalue_reference_v<T>) s = "lvalue-ref";
    else if (std::is_rvalue_reference_v<T>) s = "rvalue-ref";
    else s = "value";
    using U = std::remove_reference_t<T>;
    if (std::is_const_v<U>) s += " const";
    return s;
}

// ---------------------------------------------------------------------------
// 1. Three parameter forms deduce T differently. We report T via the helper.
// ---------------------------------------------------------------------------
template <typename T>
void by_value(T) {
    std::cout << "    by_value    -> T = " << type_category<T>() << '\n';
}
template <typename T>
void by_const_ref(const T&) {
    std::cout << "    by_const_ref-> T = " << type_category<T>() << '\n';
}
template <typename T>
void by_fwd_ref(T&&) {  // forwarding reference: deduces lvalue-ref for lvalues
    std::cout << "    by_fwd_ref  -> T = " << type_category<T>()
              << ", T&& = " << type_category<T&&>() << '\n';
}

void demo_deduction_forms() {
    std::cout << "Demo: deduction differs by parameter form\n";
    int x = 5;
    const int cx = 5;
    std::cout << "  passing lvalue int x:\n";
    by_value(x);       // T = int (const/ref stripped)
    by_const_ref(x);   // T = int
    by_fwd_ref(x);     // T = int& -> forwarding ref binds lvalue
    std::cout << "  passing const lvalue cx:\n";
    by_value(cx);      // T = int (top-level const dropped on copy)
    by_fwd_ref(cx);    // T = const int&
    std::cout << "  passing rvalue 42:\n";
    by_fwd_ref(42);    // T = int -> T&& is int&&
}

// ---------------------------------------------------------------------------
// 2. Reference collapsing rule, made explicit with type traits.
//    Only T&& && stays &&; anything with an lvalue-ref collapses to &.
// ---------------------------------------------------------------------------
void demo_reference_collapsing() {
    std::cout << "Demo: reference collapsing (& wins over &&)\n";
    using L = int&;
    using R = int&&;
    std::cout << "  int& &   is lvalue-ref? " << std::is_lvalue_reference_v<L&> << '\n';
    std::cout << "  int& &&  is lvalue-ref? " << std::is_lvalue_reference_v<L&&> << '\n';
    std::cout << "  int&& &  is lvalue-ref? " << std::is_lvalue_reference_v<R&> << '\n';
    std::cout << "  int&& && is rvalue-ref? " << std::is_rvalue_reference_v<R&&> << '\n';
}

// ---------------------------------------------------------------------------
// 3. auto vs decltype. auto strips top-level const and references; decltype
//    preserves the declared type and, for expressions, encodes value category.
// ---------------------------------------------------------------------------
void demo_auto_vs_decltype() {
    std::cout << "Demo: auto strips const/ref; decltype preserves them\n";
    const int c = 7;
    auto a = c;               // int -- const dropped, a is a mutable copy
    a += 1;
    decltype(c) d = 100;      // const int -- preserved (d is const)
    int y = 3;
    int& yr = y;
    [[maybe_unused]] auto a2 = yr;  // int -- reference dropped, a2 is a copy
    a2 += 10;                 // does not touch y (a2 is discarded; y is checked below)
    std::cout << "  auto a (was const 7) mutated to " << a << '\n';
    std::cout << "  decltype(c) d is const int = " << d << '\n';
    std::cout << "  y after mutating copy a2 = " << y << " (unchanged)\n";
    // decltype of a parenthesized lvalue expression yields an lvalue reference.
    std::cout << "  decltype(y)   is ref? " << std::is_reference_v<decltype(y)> << '\n';
    std::cout << "  decltype((y)) is ref? " << std::is_reference_v<decltype((y))> << '\n';
}

// ---------------------------------------------------------------------------
// 4. decltype(auto) for a wrapper that must preserve the callee's exact return
//    category. `auto` here would copy; `decltype(auto)` returns the reference.
// ---------------------------------------------------------------------------
std::map<std::string, int> g_registry{{"alpha", 1}};

decltype(auto) lookup_ref(const std::string& key) {
    // operator[] returns int&; decltype(auto) propagates that reference out.
    return g_registry[key];
}

void demo_decltype_auto() {
    std::cout << "Demo: decltype(auto) preserves a returned reference\n";
    lookup_ref("alpha") = 999;  // works only if a reference was returned
    std::cout << "  registry[alpha] after ref write = " << g_registry["alpha"] << '\n';
}

// ---------------------------------------------------------------------------
// 5. Perfect forwarding: a wrapper that forwards its argument's value category
//    to the wrapped call, avoiding any extra copy or move.
// ---------------------------------------------------------------------------
struct Payload {
    std::string tag;
    Payload(const Payload&) { tag = "copied"; }
    Payload(Payload&&) noexcept { tag = "moved"; }
    Payload() = default;
    explicit Payload(std::string t) : tag(std::move(t)) {}
};

template <typename F, typename Arg>
decltype(auto) invoke_forwarding(F&& f, Arg&& arg) {
    // std::forward<Arg> restores the original value category captured by Arg&&.
    return std::forward<F>(f)(std::forward<Arg>(arg));
}

void demo_perfect_forwarding() {
    std::cout << "Demo: perfect forwarding preserves copy vs move\n";
    auto sink = [](Payload p) { return p.tag; };
    Payload lv;
    std::cout << "  forwarding lvalue -> " << invoke_forwarding(sink, lv) << '\n';
    std::cout << "  forwarding rvalue -> " << invoke_forwarding(sink, Payload{}) << '\n';
}

// ---------------------------------------------------------------------------
// 6. CTAD: class template argument deduction with a user deduction guide.
// ---------------------------------------------------------------------------
template <typename T>
struct Boxed {
    T value;
};
// Deduction guide: Boxed{expr} deduces T from the initializer's decayed type.
template <typename T>
Boxed(T) -> Boxed<T>;

void demo_ctad() {
    std::cout << "Demo: class template argument deduction (CTAD)\n";
    Boxed b1{42};           // Boxed<int>
    Boxed b2{std::string{"hft"}};  // Boxed<std::string>
    std::cout << "  Boxed{42}.value          = " << b1.value << '\n';
    std::cout << "  Boxed{string(hft)}.value = " << b2.value << '\n';
    std::pair p{1, 2.5};    // library deduction guide -> pair<int,double>
    std::cout << "  std::pair p{1, 2.5} -> first=" << p.first
              << " second=" << p.second << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 17: Template Argument Deduction, auto, decltype(auto)\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "deduction for by-value, by-reference, forwarding params",
        "reference collapsing and forwarding references",
        "auto deduction vs decltype",
        "decltype(auto) for return-type propagation",
        "std::forward and perfect forwarding",
        "array/function decay in by-value deduction",
        "class template argument deduction (CTAD) and guides"
    });
    curriculum::demo_deduction_forms();
    curriculum::demo_reference_collapsing();
    curriculum::demo_auto_vs_decltype();
    curriculum::demo_decltype_auto();
    curriculum::demo_perfect_forwarding();
    curriculum::demo_ctad();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Template argument deduction — how the compiler infers
//   template parameters from call arguments
//   https://en.cppreference.com/w/cpp/language/template_argument_deduction
// - cppreference: decltype specifier — deducing the exact type and value
//   category of an expression
//   https://en.cppreference.com/w/cpp/language/decltype
// - Scott Meyers, Effective Modern C++, Items 1-3 — template type deduction,
//   auto deduction, and decltype, and how they differ
// =============================================================================
