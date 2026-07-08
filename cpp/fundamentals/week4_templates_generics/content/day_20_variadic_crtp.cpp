#include <cstdint>
#include <iostream>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

/*
Day 20: Variadic Templates, Fold Expressions, and CRTP
======================================================

This day closes the week with the two techniques that let you write generic code
over an arbitrary number of types and get static polymorphism with zero virtual
overhead. Variadic templates + fold expressions are how modern libraries
implement tuple, make_shared, and printf-style APIs. CRTP (the Curiously
Recurring Template Pattern) gives you interface reuse and compile-time dispatch
without a vtable -- the pattern of choice on an HFT hot path.

Topics Covered:
    1. variadic template parameter packs and sizeof...(pack)
    2. C++17 fold expressions (unary/binary, left/right)
    3. pack expansion in function calls and initializer lists
    4. perfect-forwarding a pack (variadic emplace-style factory)
    5. CRTP for static polymorphism (no vtable, fully inlinable)
    6. CRTP for mixin behavior / code reuse
    7. static vs dynamic dispatch trade-offs on the latency-critical path

Expert checkpoints:
    - Expand a fold expression by hand: (... op args) vs (args op ...) vs init forms.
    - Explain why CRTP dispatch is resolved at compile time and can inline.
    - State the CRTP hazard: calling a derived method before the object is constructed.
    - Contrast CRTP with virtual functions on binary size and branch prediction.

HFT angle:
    A market-data feed handler defines one CRTP base `Handler<Derived>` whose
    `on_message` calls `static_cast<Derived*>(this)->handle(...)`. Every concrete
    handler is monomorphized and inlined -- no virtual call, no indirect-branch
    misprediction per tick. Fold expressions let a single `log(...)` fan out over
    all fields with no loop and no allocation.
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
// 1. Variadic sum via a binary left fold: (init + ... + args) expands to
//    ((0 + a0) + a1) + a2 ... -- one expression, no recursion, no loop.
// ---------------------------------------------------------------------------
template <typename... Ts>
auto sum_all(Ts... args) {
    return (0 + ... + args);  // binary left fold with identity 0
}

template <typename... Ts>
std::size_t count_args(Ts...) {
    return sizeof...(Ts);  // pack size is a compile-time constant
}

void demo_fold_arithmetic() {
    std::cout << "Demo: variadic sum via a fold expression\n";
    std::cout << "  sum_all(1,2,3,4,5)   = " << sum_all(1, 2, 3, 4, 5) << '\n';
    std::cout << "  sum_all(1.5, 2.5)    = " << sum_all(1.5, 2.5) << '\n';
    std::cout << "  count_args(a,b,c)    = " << count_args(10, 20, 30) << '\n';
}

// ---------------------------------------------------------------------------
// 2. Fold over a logical operator and over the comma operator. all_true uses
//    a unary left fold with &&; print_all uses a comma fold to visit each arg.
// ---------------------------------------------------------------------------
template <typename... Ts>
bool all_true(Ts... flags) {
    return (... && flags);  // unary left fold; empty pack would be true
}

template <typename... Ts>
void print_all(const Ts&... args) {
    std::cout << "  fields:";
    // Comma fold: evaluate the print expression once per pack element.
    ((std::cout << ' ' << args), ...);
    std::cout << '\n';
}

void demo_fold_logical_comma() {
    std::cout << "Demo: logical fold and comma-fold pack visiting\n";
    std::cout << "  all_true(true,true,false) = " << all_true(true, true, false) << '\n';
    std::cout << "  all_true(true,true)       = " << all_true(true, true) << '\n';
    print_all(42, "AAPL", 100.25, 'B');
}

// ---------------------------------------------------------------------------
// 3. Perfect-forwarding a pack: a factory that forwards every argument's value
//    category into the constructor -- the variadic emplace pattern.
// ---------------------------------------------------------------------------
struct Trade {
    std::string sym;
    std::int64_t px;
    std::int64_t qty;
    Trade(std::string s, std::int64_t p, std::int64_t q)
        : sym(std::move(s)), px(p), qty(q) {}
};

template <typename T, typename... Args>
T make(Args&&... args) {
    return T(std::forward<Args>(args)...);  // pack expansion inside the call
}

void demo_variadic_factory() {
    std::cout << "Demo: perfect-forwarding a parameter pack (emplace-style)\n";
    Trade t = make<Trade>(std::string{"AAPL"}, 10050, 200);
    std::cout << "  make<Trade>(...) -> " << t.sym << " px=" << t.px
              << " qty=" << t.qty << '\n';
}

// ---------------------------------------------------------------------------
// 4. CRTP for static polymorphism. The base calls into the derived type via a
//    static_cast; there is no vtable and the call is a candidate for inlining.
// ---------------------------------------------------------------------------
template <typename Derived>
struct FeedHandler {
    void on_message(std::int64_t seq) {
        // Compile-time dispatch: resolved to Derived::handle, no virtual call.
        static_cast<Derived*>(this)->handle(seq);
    }
    // A default the derived type may or may not override by hiding.
    void handle(std::int64_t seq) {
        std::cout << "    base default handled seq=" << seq << '\n';
    }
};

struct QuoteHandler : FeedHandler<QuoteHandler> {
    std::int64_t processed = 0;
    void handle(std::int64_t seq) {
        ++processed;
        std::cout << "    QuoteHandler handled seq=" << seq << '\n';
    }
};

void demo_crtp_dispatch() {
    std::cout << "Demo: CRTP static polymorphism (no vtable)\n";
    QuoteHandler h;
    h.on_message(1001);
    h.on_message(1002);
    std::cout << "  processed=" << h.processed << '\n';
}

// ---------------------------------------------------------------------------
// 5. CRTP as a mixin: inject comparison operators derived from a single
//    less_than the concrete type provides. Classic "Barton-Nackman" style reuse.
// ---------------------------------------------------------------------------
template <typename Derived>
struct Comparable {
    friend bool operator>(const Derived& a, const Derived& b) { return b.less_than(a); }
    friend bool operator==(const Derived& a, const Derived& b) {
        return !a.less_than(b) && !b.less_than(a);
    }
    friend bool operator<(const Derived& a, const Derived& b) { return a.less_than(b); }
};

struct Version : Comparable<Version> {
    int major, minor;
    Version(int maj, int min) : major(maj), minor(min) {}
    bool less_than(const Version& o) const {
        return (major != o.major) ? (major < o.major) : (minor < o.minor);
    }
};

void demo_crtp_mixin() {
    std::cout << "Demo: CRTP mixin synthesizes operators from less_than\n";
    Version a{1, 4}, b{1, 9};
    std::cout << "  (1.4 < 1.9) = " << (a < b) << '\n';
    std::cout << "  (1.4 > 1.9) = " << (a > b) << '\n';
    std::cout << "  (1.4 ==1.4) = " << (a == Version{1, 4}) << '\n';
}

// ---------------------------------------------------------------------------
// 6. Tie variadics and CRTP together: apply a callable to every element of a
//    tuple using an index sequence -- the foundation of std::apply.
// ---------------------------------------------------------------------------
template <typename Tuple, typename F, std::size_t... Is>
void for_each_impl(Tuple&& t, F&& f, std::index_sequence<Is...>) {
    (f(std::get<Is>(std::forward<Tuple>(t))), ...);  // comma fold over indices
}
template <typename Tuple, typename F>
void for_each_element(Tuple&& t, F&& f) {
    constexpr auto n = std::tuple_size_v<std::remove_reference_t<Tuple>>;
    for_each_impl(std::forward<Tuple>(t), std::forward<F>(f),
                  std::make_index_sequence<n>{});
}

void demo_tuple_for_each() {
    std::cout << "Demo: fold + index_sequence to walk a tuple\n";
    auto tup = std::make_tuple(1, std::string{"two"}, 3.0);
    std::cout << "  elements:";
    for_each_element(tup, [](const auto& x) { std::cout << ' ' << x; });
    std::cout << '\n';
}

}  // namespace curriculum


int main() {
    std::cout << "Day 20: Variadic Templates, Fold Expressions, CRTP\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "variadic parameter packs and sizeof...(pack)",
        "C++17 fold expressions (unary/binary, left/right)",
        "pack expansion in calls and initializer lists",
        "perfect-forwarding a pack (variadic factory)",
        "CRTP for static polymorphism (no vtable)",
        "CRTP for mixin behavior / code reuse",
        "static vs dynamic dispatch on the latency-critical path"
    });
    curriculum::demo_fold_arithmetic();
    curriculum::demo_fold_logical_comma();
    curriculum::demo_variadic_factory();
    curriculum::demo_crtp_dispatch();
    curriculum::demo_crtp_mixin();
    curriculum::demo_tuple_for_each();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference: Parameter pack — variadic template packs and pack expansion
//   https://en.cppreference.com/w/cpp/language/parameter_pack
// - cppreference: Templates — CRTP builds static polymorphism on a class
//   template parameterized over its derived type
//   https://en.cppreference.com/w/cpp/language/templates
// =============================================================================
