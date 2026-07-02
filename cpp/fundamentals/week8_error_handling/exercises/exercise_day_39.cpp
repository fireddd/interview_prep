#include <iostream>
#include <string>
#include <utility>
#include <variant>
#include <vector>

/*
Exercise - Day 39: Error Codes and expected<T,E>
================================================

Instructions:
    1. Read the topics and quiz answers.
    2. Fill in the TODO blocks before looking at solution_demo().
    3. Compile through the top-level CMake project or run this file directly.

TOOLCHAIN NOTE: std::expected is C++23 and is NOT available on this toolchain
(Apple clang 17 / libc++ under -std=c++20). This exercise defines a small
Expected<T,E> value type with the same shape. On a C++23 toolchain you would
`#include <expected>` and use std::expected unchanged.

Problem:
    Implement `parse_price(text)` that returns an Expected<double, ParseError>.
    It must NOT throw and NOT use errno-style out-params: the return value is
    the error channel. Reject empty input, non-numeric input, and negative
    prices with distinct error codes. Then process a batch of inputs, counting
    successes and failures with plain branches (no exceptions).

Quiz:
Q1: Why prefer expected<T,E> over exceptions on a hot path?
A1: no stack unwinding, the failure branch is an ordinary predictable branch you
    can benchmark, no exception-table lookup

Q2: What must a caller do before reading errno after a C call?
A2: check the call's own return value AND clear errno beforehand, since success
    does not reset it

Q3: What does std::error_code carry beyond an int, and why does it matter?
A3: a category, so int 0 in one subsystem is distinct from int 0 in another and
    messages/comparisons are well-defined

Q4: When are exceptions still the right choice?
A4: rare, cannot-continue, cold-path failures (startup/config) where separating
    the happy path is worth the unwinding cost
*/


namespace curriculum {

void print_topics(const std::vector<std::string>& topics) {
    std::cout << "Topics covered:\n";
    for (const auto& topic : topics) {
        std::cout << "  - " << topic << '\n';
    }
    std::cout << '\n';
}

enum class ParseError { empty_input, not_a_number, negative_price };

const char* to_string(ParseError e) {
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
    if (text.empty()) return make_unexpected(ParseError::empty_input);
    std::size_t pos = 0;
    double v = 0.0;
    try {
        v = std::stod(text, &pos);      // stod throws internally; we convert to a code
    } catch (...) {
        return make_unexpected(ParseError::not_a_number);
    }
    if (pos != text.size())  return make_unexpected(ParseError::not_a_number);
    if (v < 0.0)             return make_unexpected(ParseError::negative_price);
    return v;
}

}  // namespace curriculum


void todo_practice() {
    std::cout << "TODO practice for Day 39: Error Codes and expected<T,E>\n";
    std::cout << "  - Implement parse_price returning Expected<double, ParseError>.\n";
    std::cout << "  - Process a batch with plain branches; count ok vs errors.\n";
    std::cout << "  - Add a std::error_code variant and compare ergonomics.\n";
}

void solution_demo() {
    using curriculum::parse_price;
    using curriculum::to_string;

    const std::vector<std::string> inputs{"101.5", "", "abc", "-3.0", "42"};
    int ok = 0, bad = 0;
    for (const auto& in : inputs) {
        auto r = parse_price(in);
        if (r) {                                  // ordinary branch, no throw
            ++ok;
            std::cout << "  ok    \"" << in << "\" -> " << r.value() << '\n';
        } else {
            ++bad;
            std::cout << "  error \"" << in << "\" -> " << to_string(r.error()) << '\n';
        }
    }
    std::cout << "  batch summary: ok=" << ok << " bad=" << bad
              << " (zero exceptions escaped)\n";
}

int main() {
    curriculum::print_topics({
        "errno vs error_code vs expected",
        "expected<T,E>: the return value is the error channel",
        "value-based errors avoid stack unwinding",
        "exceptions belong on the cold path"
    });
    todo_practice();
    std::cout << "\nReference solution demo:\n";
    solution_demo();
    return 0;
}
