#include <cerrno>
#include <cstring>
#include <iostream>
#include <string>
#include <system_error>
#include <utility>
#include <variant>
#include <vector>

/*
Day 39: Error Codes, std::error_code, and expected<T,E>
=======================================================

C++ language-fundamentals module (HFT-interview oriented). This day compares
the three families of error reporting available to a C++ engineer: C-style
errno, the type-safe std::error_code / std::error_condition machinery, and
value-based expected<T,E>. We finish with when each fits in an HFT system.

TOOLCHAIN NOTE: std::expected is C++23. This toolchain (Apple clang 17 /
libc++) does NOT provide <expected> under -std=c++20 (verified: "no member
named 'expected' in namespace 'std'"). So this file defines a small
Expected<T,E> value type with the same shape and notes it here. On a C++23
libstdc++ toolchain you would `#include <expected>` and use std::expected
unchanged.

Topics Covered:
    1. errno: thread-local global, easy to forget to check, no type safety
    2. std::error_code: a value (category + int) — portable, comparable, cheap
    3. std::error_condition and portable comparison across categories
    4. custom error categories via std::error_category
    5. expected<T,E>: the return value IS the error channel (no out-params)
    6. exceptions vs error_code vs expected — the decision matrix
    7. HFT angle: value-based errors on the hot path (no unwinding, branch
       predictor friendly, latency you can measure)

Expert checkpoints:
    - errno is set only on failure and never cleared on success — always check
      the function's own return before reading errno.
    - error_code carries a category so 3 different subsystems can share int 0.
    - Prefer expected/Result on the hot path; reserve exceptions for cold,
      exceptional, "cannot continue" situations.
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

// ===========================================================================
// Minimal Expected<T,E> — stands in for C++23 std::expected on this toolchain.
// Shape mirrors the standard: holds either a value (T) or an error (E).
// ===========================================================================
template <class E>
struct Unexpected {
    E error;
};
template <class E>
Unexpected<E> make_unexpected(E e) { return Unexpected<E>{std::move(e)}; }

template <class T, class E>
class Expected {
    std::variant<T, E> data_;
    bool has_value_;
public:
    Expected(T value) : data_(std::move(value)), has_value_(true) {}
    Expected(Unexpected<E> u) : data_(std::move(u.error)), has_value_(false) {}

    bool has_value() const noexcept { return has_value_; }
    explicit operator bool() const noexcept { return has_value_; }

    const T& value() const { return std::get<T>(data_); }
    T& value() { return std::get<T>(data_); }
    const E& error() const { return std::get<E>(data_); }

    const T& operator*() const { return std::get<T>(data_); }

    // value_or: return the contained value or a fallback (never throws here).
    T value_or(T fallback) const {
        return has_value_ ? std::get<T>(data_) : fallback;
    }
};

// ---------------------------------------------------------------------------
// 1. errno: the C legacy. A thread-local int set by C library / syscalls on
// failure. Problems: nothing forces you to check it; it is only meaningful
// immediately after a call that documents it; success does not reset it.
// ---------------------------------------------------------------------------
void demo_errno() {
    std::cout << "Demo: errno is a set-on-failure thread-local int\n";
    errno = 0;                       // must clear before, since success won't
    char* end = nullptr;
    // strtol reports overflow via errno == ERANGE.
    long v = std::strtol("99999999999999999999", &end, 10);
    if (errno == ERANGE) {
        std::cout << "  strtol overflow: errno=ERANGE msg=\""
                  << std::strerror(errno) << "\" (clamped=" << v << ")\n";
    } else {
        std::cout << "  parsed=" << v << '\n';
    }
}

// ---------------------------------------------------------------------------
// 2 & 3. std::error_code: a (category, value) pair passed BY VALUE. It is
// cheap, comparable, and each subsystem gets its own category so int 0 in the
// generic category differs from int 0 in a socket category. error_condition
// lets you compare portably regardless of the underlying platform code.
// ---------------------------------------------------------------------------
void demo_error_code() {
    std::cout << "Demo: std::error_code carries category + value\n";
    std::error_code ec = std::make_error_code(std::errc::permission_denied);
    std::cout << "  ec.value()=" << ec.value()
              << " category=\"" << ec.category().name() << "\""
              << " message=\"" << ec.message() << "\"\n";
    // Portable comparison via error_condition: matches regardless of platform
    // errno numbering.
    bool is_perm = (ec == std::errc::permission_denied);
    std::cout << "  ec == errc::permission_denied -> " << is_perm << '\n';
    // A default-constructed error_code is the "no error" sentinel.
    std::error_code ok;
    std::cout << "  default error_code truthy(has error)=" << static_cast<bool>(ok) << '\n';
}

// ---------------------------------------------------------------------------
// 4. Custom error category: model a domain's failures as an enum + category so
// they slot into the std::error_code machinery (comparable, printable).
// ---------------------------------------------------------------------------
enum class OrderError { none = 0, rejected, throttled, stale_book };

class OrderErrorCategory : public std::error_category {
public:
    const char* name() const noexcept override { return "order"; }
    std::string message(int ev) const override {
        switch (static_cast<OrderError>(ev)) {
            case OrderError::none:       return "ok";
            case OrderError::rejected:   return "venue rejected order";
            case OrderError::throttled:  return "rate limit exceeded";
            case OrderError::stale_book: return "quote older than tolerance";
        }
        return "unknown order error";
    }
};
const std::error_category& order_category() {
    static OrderErrorCategory c;
    return c;
}
std::error_code make_error_code(OrderError e) {
    return {static_cast<int>(e), order_category()};
}

void demo_custom_category() {
    std::cout << "Demo: custom std::error_category for a domain\n";
    std::error_code ec = make_error_code(OrderError::throttled);
    std::cout << "  category=\"" << ec.category().name()
              << "\" value=" << ec.value()
              << " message=\"" << ec.message() << "\"\n";
}

// ---------------------------------------------------------------------------
// 5. expected<T,E>: the return type is the error channel. No output parameter,
// no separate errno read, no exception. The caller must inspect the result to
// get the value, which makes forgetting to check awkward by construction.
// ---------------------------------------------------------------------------
Expected<double, OrderError> price_check(double bid, double ask) {
    if (bid <= 0 || ask <= 0) return make_unexpected(OrderError::rejected);
    if (ask < bid)            return make_unexpected(OrderError::stale_book);
    return (bid + ask) / 2.0;  // implicit conversion into the value channel
}

void demo_expected() {
    std::cout << "Demo: expected<T,E> returns value-or-error inline\n";
    auto good = price_check(100.0, 100.5);
    auto bad  = price_check(101.0, 100.0);
    std::cout << "  good: has_value=" << good.has_value()
              << " mid=" << good.value_or(-1) << '\n';
    std::cout << "  bad:  has_value=" << bad.has_value()
              << " error=\"" << make_error_code(bad.error()).message() << "\"\n";
}

// ---------------------------------------------------------------------------
// 6. The decision matrix (see comment; demo shows all three side by side).
//   exceptions   : rare, cannot-continue, cold path; separates happy path
//   error_code   : cross-boundary/ABI, C interop, OS/library errors
//   expected     : expected-and-frequent failures on the hot path; explicit
// ---------------------------------------------------------------------------
void demo_decision_matrix() {
    std::cout << "Demo: three channels, same failure, different tradeoffs\n";
    // exception style (cold path)
    try {
        throw std::system_error(make_error_code(OrderError::rejected));
    } catch (const std::system_error& e) {
        std::cout << "  exception : " << e.what() << '\n';
    }
    // error_code style (boundary)
    std::error_code ec = make_error_code(OrderError::rejected);
    std::cout << "  error_code: check-and-branch, msg=\"" << ec.message() << "\"\n";
    // expected style (hot path)
    Expected<int, OrderError> r = make_unexpected(OrderError::rejected);
    std::cout << "  expected  : if(!r) branch, has_value=" << r.has_value() << '\n';
}

// ---------------------------------------------------------------------------
// 7. HFT angle: on the hot path use value-based errors (expected / status
// enums). No stack unwinding, the failure branch is an ordinary, predictable
// branch you can benchmark, and there is no exception table lookup. Reserve
// exceptions for startup/config where a failure is fatal and rare.
// ---------------------------------------------------------------------------
void demo_hft_hot_path_errors() {
    std::cout << "Demo: HFT hot path uses branchy value errors, not throws\n";
    int rejects = 0, fills = 0;
    for (int i = 0; i < 6; ++i) {
        auto r = price_check(100.0 + i, (i % 3 == 0) ? 90.0 : 100.5 + i);
        if (r) ++fills; else ++rejects;   // plain branch, no unwinding cost
    }
    std::cout << "  processed 6 ticks: fills=" << fills
              << " rejects=" << rejects << " (zero exceptions thrown)\n";
}

}  // namespace curriculum


int main() {
    std::cout << "Day 39: Error Codes, std::error_code, and expected<T,E>\n";
    std::cout << std::string(72, '=') << "\n";
    curriculum::print_topics({
        "errno: legacy thread-local, no type safety",
        "std::error_code: category + value, cheap and comparable",
        "std::error_condition: portable cross-category comparison",
        "custom std::error_category for domain errors",
        "expected<T,E>: the return value is the error channel",
        "exceptions vs error_code vs expected decision matrix",
        "HFT: value-based errors on the hot path (no unwinding)"
    });
    curriculum::demo_errno();
    curriculum::demo_error_code();
    curriculum::demo_custom_category();
    curriculum::demo_expected();
    curriculum::demo_decision_matrix();
    curriculum::demo_hft_hot_path_errors();
    return 0;
}

// =============================================================================
// FURTHER READING
// =============================================================================
// - cppreference — std::error_code: a cheap (category + int) value for
//   portable, comparable error reporting without exceptions.
//   https://en.cppreference.com/w/cpp/error/error_code
// - cppreference — std::error_condition: portable comparison of error_codes
//   across categories (so distinct subsystems can share int 0).
//   https://en.cppreference.com/w/cpp/error/error_condition
// - cppreference — std::expected (C++23): make the return value itself the
//   error channel — no out-params, no unwinding on the hot path.
//   https://en.cppreference.com/w/cpp/utility/expected
// =============================================================================
