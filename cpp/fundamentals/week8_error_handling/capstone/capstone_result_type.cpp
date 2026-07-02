#include <iostream>
#include <string>
#include <type_traits>
#include <utility>
#include <variant>
#include <vector>

/*
Capstone - Week 8: A Result<T, E> Type with Monadic Operations
==============================================================

C++ language-fundamentals capstone (HFT-interview oriented). This file builds
an expected-like `Result<T, E>` value type from scratch and gives it the
monadic combinators that make value-based error handling composable:

    - map(f)      : transform the success value; errors pass through untouched
    - and_then(f) : chain another fallible step returning Result<U, E>
    - or_else(f)  : recover from an error, returning Result<T, E>
    - value_or(x) : extract the value or a fallback

We then run an order-validation pipeline TWICE -- once with Result, once with
exceptions -- to contrast the two styles on the same problem.

TOOLCHAIN NOTE: std::expected (C++23) is not available here (Apple clang 17 /
libc++ under -std=c++20; verified "no member named 'expected'"). Result<T, E>
is our stand-in and demonstrates exactly what std::expected offers plus the
monadic interface that std::expected also gained in C++23. On a C++23 libstdc++
toolchain you could replace Result with std::expected and keep the same code
shape (map / and_then / or_else / value_or are all standard there).

Topics demonstrated:
    1. A discriminated-union Result<T, E> (value XOR error) with value semantics
    2. Monadic map / and_then / or_else for railway-oriented error handling
    3. A composable, exception-free validation pipeline (the HFT hot-path style)
    4. The same pipeline in exception style, for a direct comparison
    5. Why the value-based version has no unwinding cost and explicit flow
*/


namespace curriculum {

// ===========================================================================
// Result<T, E>: holds either a T (success) or an E (error), never both.
// ===========================================================================
template <class E> struct Err { E value; };
template <class E> Err<E> make_err(E e) { return Err<E>{std::move(e)}; }

template <class T, class E>
class Result {
    std::variant<T, E> data_;
    bool ok_;
public:
    using value_type = T;
    using error_type = E;

    Result(T v) : data_(std::move(v)), ok_(true) {}
    Result(Err<E> e) : data_(std::move(e.value)), ok_(false) {}

    bool has_value() const noexcept { return ok_; }
    explicit operator bool() const noexcept { return ok_; }

    const T& value() const& { return std::get<T>(data_); }
    T& value() & { return std::get<T>(data_); }
    const E& error() const& { return std::get<E>(data_); }

    T value_or(T fallback) const& { return ok_ ? std::get<T>(data_) : fallback; }

    // map(f): T -> U. On success, apply f and rewrap; on error, propagate E.
    // Result<T,E>::map(f) -> Result<U,E>.
    template <class F>
    auto map(F&& f) const& -> Result<std::invoke_result_t<F, const T&>, E> {
        using U = std::invoke_result_t<F, const T&>;
        if (ok_) return Result<U, E>(f(std::get<T>(data_)));
        return Result<U, E>(make_err(std::get<E>(data_)));
    }

    // and_then(f): T -> Result<U,E>. Chains a fallible step; short-circuits on
    // the first error (the essence of railway-oriented programming).
    template <class F>
    auto and_then(F&& f) const& -> std::invoke_result_t<F, const T&> {
        using R = std::invoke_result_t<F, const T&>;
        if (ok_) return f(std::get<T>(data_));
        return R(make_err(std::get<E>(data_)));
    }

    // or_else(f): E -> Result<T,E>. Recovery hook; runs only on the error path.
    template <class F>
    Result<T, E> or_else(F&& f) const& {
        if (ok_) return *this;
        return f(std::get<E>(data_));
    }
};

// ===========================================================================
// Domain: validate and enrich an incoming order through a pipeline of steps,
// each of which can fail. This is the pattern hot-path code uses instead of
// throwing: every step returns a Result and the combinators wire them up.
// ===========================================================================
enum class OrderError { bad_symbol, bad_qty, price_out_of_band, throttled };

const char* describe(OrderError e) {
    switch (e) {
        case OrderError::bad_symbol:        return "unknown symbol";
        case OrderError::bad_qty:           return "quantity must be positive and <= 10000";
        case OrderError::price_out_of_band: return "price outside allowed band";
        case OrderError::throttled:         return "rate limit exceeded";
    }
    return "unknown";
}

struct RawOrder { std::string symbol; int qty; double price; };
struct PricedOrder { std::string symbol; int qty; double price; double notional; };

Result<RawOrder, OrderError> check_symbol(RawOrder o) {
    if (o.symbol.empty() || o.symbol.size() > 8) return make_err(OrderError::bad_symbol);
    return o;
}
Result<RawOrder, OrderError> check_qty(RawOrder o) {
    if (o.qty <= 0 || o.qty > 10000) return make_err(OrderError::bad_qty);
    return o;
}
Result<PricedOrder, OrderError> price_and_band(const RawOrder& o) {
    if (o.price < 1.0 || o.price > 1000.0) return make_err(OrderError::price_out_of_band);
    return PricedOrder{o.symbol, o.qty, o.price, o.price * o.qty};
}

// The whole pipeline composed with and_then / map -- no exceptions, and the
// first failing stage short-circuits the rest.
Result<PricedOrder, OrderError> validate_result_style(const RawOrder& in) {
    return check_symbol(in)
        .and_then(check_qty)
        .and_then(price_and_band)
        .map([](PricedOrder p) {                 // enrich: round notional
            p.notional = static_cast<double>(static_cast<long long>(p.notional * 100)) / 100.0;
            return p;
        });
}

// ---- Exception-style version of the SAME pipeline, for comparison ----
struct OrderException {
    OrderError code;
    const char* what() const { return describe(code); }
};

PricedOrder validate_exception_style(const RawOrder& in) {
    if (in.symbol.empty() || in.symbol.size() > 8) throw OrderException{OrderError::bad_symbol};
    if (in.qty <= 0 || in.qty > 10000)             throw OrderException{OrderError::bad_qty};
    if (in.price < 1.0 || in.price > 1000.0)       throw OrderException{OrderError::price_out_of_band};
    double notional = in.price * in.qty;
    notional = static_cast<double>(static_cast<long long>(notional * 100)) / 100.0;
    return PricedOrder{in.symbol, in.qty, in.price, notional};
}

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics demonstrated:\n";
    for (const auto& t : topics) std::cout << "  - " << t << '\n';
    std::cout << '\n';
}

void demo_result_pipeline() {
    std::cout << "Demo: Result<T,E> pipeline via and_then / map (no exceptions)\n";
    const std::vector<RawOrder> orders{
        {"AAPL", 100, 190.25},   // ok
        {"", 100, 190.25},       // bad symbol
        {"MSFT", -5, 400.0},     // bad qty
        {"NVDA", 50, 5000.0},    // price out of band
    };
    for (const auto& o : orders) {
        auto r = validate_result_style(o);
        if (r) {
            std::cout << "  ok    " << r.value().symbol
                      << " notional=" << r.value().notional << '\n';
        } else {
            std::cout << "  error [" << o.symbol << "] -> " << describe(r.error()) << '\n';
        }
    }
}

void demo_or_else_recovery() {
    std::cout << "Demo: or_else recovers on the error path\n";
    // A throttled order recovers to a "queued" sentinel priced at 0.
    Result<PricedOrder, OrderError> throttled = make_err(OrderError::throttled);
    auto recovered = throttled.or_else([](OrderError e) -> Result<PricedOrder, OrderError> {
        std::cout << "    recovering from: " << describe(e) << '\n';
        return PricedOrder{"QUEUED", 0, 0.0, 0.0};
    });
    std::cout << "  after or_else: symbol=" << recovered.value().symbol << '\n';
}

void demo_exception_comparison() {
    std::cout << "Demo: same pipeline in exception style (for contrast)\n";
    const std::vector<RawOrder> orders{{"AAPL", 100, 190.25}, {"NVDA", 50, 5000.0}};
    for (const auto& o : orders) {
        try {
            auto p = validate_exception_style(o);
            std::cout << "  ok    " << p.symbol << " notional=" << p.notional << '\n';
        } catch (const OrderException& e) {
            std::cout << "  error [" << o.symbol << "] -> " << e.what()
                      << " (stack unwound to get here)\n";
        }
    }
    std::cout << "  contrast: Result branches inline (measurable latency, no\n"
              << "  unwinding); exceptions separate the happy path but cost an\n"
              << "  unwind + table lookup on every failure -- fine cold, not hot.\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Capstone: Result<T, E> with Monadic Operations\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "Result<T,E>: value XOR error, value semantics",
        "map / and_then / or_else / value_or combinators",
        "composable exception-free validation pipeline",
        "side-by-side comparison with the exception version",
        "why value-based errors suit the HFT hot path"
    });
    curriculum::demo_result_pipeline();
    curriculum::demo_or_else_recovery();
    curriculum::demo_exception_comparison();
    return 0;
}
