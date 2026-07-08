#include <concepts>
#include <cstdint>
#include <iostream>
#include <string>
#include <type_traits>
#include <vector>

/*
Day 19: C++20 Concepts and Constraints
======================================

Concepts are named, composable predicates on template parameters. They replace
the SFINAE machinery of Day 18 with readable constraints, produce far better
diagnostics ("T does not satisfy Sortable" instead of a page of substitution
noise), and participate in overload resolution via *subsumption* -- the compiler
prefers the more-constrained overload. For an HFT codebase where templates are
everywhere, concepts are the difference between a 3-line error and a 300-line one.

Topics Covered:
    1. defining a concept and using it as a constrained template parameter
    2. the four requires-expression kinds: simple, type, compound, nested
    3. requires clauses vs the terse constrained-auto syntax
    4. standard library concepts (std::integral, std::totally_ordered, ...)
    5. concept subsumption and overload ordering (more constrained wins)
    6. constraining return types with compound requirements
    7. why concepts beat enable_if for diagnostics and expressiveness

Expert checkpoints:
    - Read a requires-expression and state exactly what it checks.
    - Explain subsumption: why the constrained overload beats the unconstrained one.
    - Distinguish `requires C<T>` (clause) from `requires { ... }` (expression).
    - Explain that a requires-expression yields a compile-time bool, nothing runtime.

HFT angle:
    An order-router template that accepts only types modeling an `Order` concept
    (has price(), qty(), side()) fails fast at the call site with a one-line
    message, instead of exploding deep inside the matching engine. Concepts turn
    template misuse into a localized compile error -- cheaper than a runtime abort.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ---------------------------------------------------------------------------
// 1. A concept is a compile-time predicate. Numeric<T> is satisfied when T is
//    an arithmetic type (integral or floating point).
// ---------------------------------------------------------------------------
template <typename T>
concept Numeric = std::integral<T> || std::floating_point<T>;

// Constrained function template: only Numeric types are accepted.
template <Numeric T>
T twice(T v) {
    return v + v;
}

void demo_basic_concept() {
    std::cout << "Demo: a Numeric concept constrains the template\n";
    std::cout << "  twice(21)   = " << twice(21) << '\n';
    std::cout << "  twice(1.25) = " << twice(1.25) << '\n';
    // twice(std::string{"x"}) would fail: "string does not satisfy Numeric".
}

// ---------------------------------------------------------------------------
// 2. A requires-expression showing all four requirement kinds. Addable<T>
//    checks that T supports the operations we need in one readable block.
// ---------------------------------------------------------------------------
template <typename T>
concept Addable = requires(T a, T b) {
    a + b;                                  // simple requirement: expression is valid
    typename T::value_type;                 // type requirement (see Bag below)
    { a += b } -> std::same_as<T&>;         // compound: valid AND returns T&
    requires sizeof(T) > 0;                 // nested requirement: a bool constraint
};

// A type that satisfies Addable.
struct Bag {
    using value_type = int;
    int total = 0;
    Bag operator+(const Bag& o) const { return Bag{total + o.total}; }
    Bag& operator+=(const Bag& o) { total += o.total; return *this; }
};

template <Addable T>
T combine(T a, T b) {
    a += b;
    return a;
}

void demo_requires_expression() {
    std::cout << "Demo: requires-expression with all four requirement kinds\n";
    std::cout << "  Addable<Bag> = " << Addable<Bag> << '\n';
    std::cout << "  Addable<int> = " << Addable<int> << " (no value_type)\n";
    Bag r = combine(Bag{10}, Bag{32});
    std::cout << "  combine(Bag{10}, Bag{32}).total = " << r.total << '\n';
}

// ---------------------------------------------------------------------------
// 3. Two equivalent constraint syntaxes plus a trailing requires clause.
// ---------------------------------------------------------------------------
// Terse constrained-auto: `std::integral auto` reads as "some integral type".
std::integral auto add_one(std::integral auto x) { return x + 1; }

// Explicit requires clause after the template parameter list.
template <typename T>
    requires std::totally_ordered<T>
T smaller(T a, T b) {
    return (b < a) ? b : a;
}

void demo_syntaxes() {
    std::cout << "Demo: terse auto syntax and a trailing requires clause\n";
    std::cout << "  add_one(41)          = " << add_one(41) << '\n';
    std::cout << "  smaller(9, 4)        = " << smaller(9, 4) << '\n';
    std::cout << "  smaller(str b, a)    = " << smaller(std::string{"b"}, std::string{"a"}) << '\n';
}

// ---------------------------------------------------------------------------
// 4. Subsumption: when two overloads are viable, the more-constrained one is
//    chosen. Here Sized subsumes nothing but is more constrained than the
//    unconstrained fallback, so containers pick the O(1) size() path.
// ---------------------------------------------------------------------------
template <typename T>
concept HasSize = requires(const T& t) {
    { t.size() } -> std::convertible_to<std::size_t>;
};

template <typename T>
std::size_t count_of(const T&) {          // fallback: unconstrained
    return 0;
}
template <HasSize T>
std::size_t count_of(const T& t) {        // more constrained: preferred for containers
    return t.size();
}

void demo_subsumption() {
    std::cout << "Demo: subsumption prefers the more-constrained overload\n";
    std::vector<int> v{1, 2, 3, 4};
    std::cout << "  count_of(vector{4 elems}) = " << count_of(v) << '\n';
    std::cout << "  count_of(int 7)           = " << count_of(7) << " (fallback)\n";
}

// ---------------------------------------------------------------------------
// 5. An HFT-flavored domain concept: Order. A router accepts only conforming
//    types; misuse is a one-line compile error at the call site.
// ---------------------------------------------------------------------------
template <typename T>
concept Order = requires(const T& o) {
    { o.price() } -> std::convertible_to<std::int64_t>;
    { o.qty() }   -> std::convertible_to<std::int64_t>;
    { o.is_buy() } -> std::convertible_to<bool>;
};

struct LimitOrder {
    std::int64_t px;
    std::int64_t quantity;
    bool buy;
    std::int64_t price() const { return px; }
    std::int64_t qty() const { return quantity; }
    bool is_buy() const { return buy; }
};

template <Order O>
std::int64_t notional(const O& o) {
    return o.price() * o.qty();
}

void demo_domain_concept() {
    std::cout << "Demo: an Order concept guards a router entry point\n";
    LimitOrder o{10050, 200, true};
    std::cout << "  Order<LimitOrder> = " << Order<LimitOrder> << '\n';
    std::cout << "  notional(o)       = " << notional(o) << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 19: C++20 Concepts and Constraints\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "defining and using a concept as a constrained parameter",
        "the four requires-expression requirement kinds",
        "requires clauses vs terse constrained-auto syntax",
        "standard library concepts",
        "subsumption and overload ordering",
        "constraining return types with compound requirements",
        "why concepts beat enable_if for diagnostics"
    });
    curriculum::demo_basic_concept();
    curriculum::demo_requires_expression();
    curriculum::demo_syntaxes();
    curriculum::demo_subsumption();
    curriculum::demo_domain_concept();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Constraints and concepts — requires-clauses, concept
//   definitions, and constrained templates
//   https://en.cppreference.com/w/cpp/language/constraints
// - CppCon Back to Basics: Concepts in C++ (Nicolai Josuttis, 2024) — writing
//   and using concepts to replace SFINAE
//   https://www.youtube.com/watch?v=jzwqTi7n-rg
// =============================================================================
