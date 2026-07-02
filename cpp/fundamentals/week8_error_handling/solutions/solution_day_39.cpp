#include <cassert>
#include <cstdio>
#include <cstddef>
#include <string>
#include <utility>
#include <variant>

/*
Solution - Day 39: Error Codes and expected<T,E>
================================================
parse_price converts std::stod's exceptions and the "trailing junk" case into
distinct error codes and returns them on the value channel; it never throws out.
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

Expected<double, ParseError> parse_price(const std::string& text) {
    if (text.empty()) return make_unexpected(ParseError::empty_input);
    std::size_t pos = 0;
    double v = 0.0;
    try {
        v = std::stod(text, &pos);      // stod throws internally; we convert to a code
    } catch (...) {
        return make_unexpected(ParseError::not_a_number);
    }
    if (pos != text.size()) return make_unexpected(ParseError::not_a_number);
    if (v < 0.0)            return make_unexpected(ParseError::negative_price);
    return v;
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
