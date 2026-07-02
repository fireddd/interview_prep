#include <cassert>
#include <cstdio>
#include <cstddef>
#include <string>
#include <utility>
#include <variant>

/*
Exercise - Day 39: Error Codes and expected<T,E>
================================================

TOOLCHAIN NOTE: This exercise defines a small Expected<T,E> value type with the
same shape as std::expected. (On Apple clang 17 / libc++ under -std=c++20 the
<expected> header is not available; on a C++23 toolchain you would
`#include <expected>` and use std::expected unchanged.)

Problem:
    Implement `parse_price(text)` returning Expected<double, ParseError>. It must
    NOT throw out to the caller and NOT use errno-style out-params: the return
    value IS the error channel. Reject with DISTINCT error codes:
      - empty input        -> ParseError::empty_input
      - non-numeric input  -> ParseError::not_a_number
        (use std::stod; if it throws, or if it does not consume the whole
         string, that is not_a_number)
      - negative price     -> ParseError::negative_price
    On success return the parsed double.

    Fill in the TODO(you) body so the tests below pass.

Quiz:
Q1: Why prefer expected<T,E> over exceptions on a hot path?
A1: no stack unwinding -- the failure branch is an ordinary, predictable branch
    you can benchmark, with no exception-table lookup.

Q2: What must a caller do before reading errno after a C call?
A2: clear errno beforehand AND check the call's own return value, since success
    does not reset errno.

Q3: What does std::error_code carry beyond an int, and why does it matter?
A3: a category, so int 0 in one subsystem is distinct from int 0 in another and
    comparisons/messages are well-defined.

Q4: When are exceptions still the right choice?
A4: rare, cannot-continue, cold-path failures (startup/config) where separating
    the happy path is worth the unwinding cost.
*/


namespace curriculum {

enum class ParseError { empty_input, not_a_number, negative_price };

inline const char* to_string(ParseError e) {
    switch (e) {
        case ParseError::empty_input:    return "empty input";
        case ParseError::not_a_number:   return "not a number";
        case ParseError::negative_price: return "negative price";
    }
    return "unknown";
}

// Minimal Expected<T,E>: holds either a value or an error (stands in for
// C++23 std::expected on this toolchain).
template <class E> struct Unexpected { E error; };
template <class E> Unexpected<E> make_unexpected(E e) { return Unexpected<E>{std::move(e)}; }

template <class T, class E>
class Expected {
    std::variant<T, E> data_;
    bool has_value_;
public:
    Expected(T v) : data_(std::move(v)), has_value_(true) {}
    Expected(Unexpected<E> u) : data_(std::move(u.error)), has_value_(false) {}
    bool has_value() const noexcept { return has_value_; }
    explicit operator bool() const noexcept { return has_value_; }
    const T& value() const { return std::get<T>(data_); }
    const E& error() const { return std::get<E>(data_); }
};

// Value-based, non-throwing parser: the return type IS the error channel.
Expected<double, ParseError> parse_price(const std::string& text) {
    // TODO(you): return the correct Expected/Unexpected for each case.
    (void)text;
    return make_unexpected(ParseError::empty_input);
}

}  // namespace curriculum


static void tests() {
    using curriculum::parse_price;
    using curriculum::ParseError;

    // Success cases carry the parsed value.
    {
        auto r = parse_price("101.5");
        assert(r.has_value());
        assert(r.value() == 101.5);
    }
    {
        auto r = parse_price("42");
        assert(r);
        assert(r.value() == 42.0);
    }

    // Distinct error codes on the error channel (no exception escapes).
    {
        auto r = parse_price("");
        assert(!r);
        assert(r.error() == ParseError::empty_input);
    }
    {
        auto r = parse_price("abc");
        assert(!r);
        assert(r.error() == ParseError::not_a_number);
    }
    {
        auto r = parse_price("12abc");   // trailing junk -> not fully consumed
        assert(!r);
        assert(r.error() == ParseError::not_a_number);
    }
    {
        auto r = parse_price("-3.0");
        assert(!r);
        assert(r.error() == ParseError::negative_price);
    }

    // Batch processing with plain branches; count ok vs errors.
    const std::string inputs[] = {"101.5", "", "abc", "-3.0", "42"};
    int ok = 0, bad = 0;
    for (const auto& in : inputs) {
        if (parse_price(in)) ++ok; else ++bad;
    }
    assert(ok == 2);
    assert(bad == 3);
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
