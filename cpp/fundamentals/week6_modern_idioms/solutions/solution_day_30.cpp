#include <cassert>
#include <cstdio>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

/*
Solution - Day 30: std::optional, std::variant, std::any
========================================================
Complete, self-checking implementation. See exercises/exercise_day_30.cpp for
the problem statement and quiz.
*/


namespace curriculum {

std::optional<int> to_int(std::string_view s) {
    if (s.empty()) return std::nullopt;
    int v = 0;
    for (char c : s) {
        if (c < '0' || c > '9') return std::nullopt;
        v = v * 10 + (c - '0');
    }
    return v;
}

using Token = std::variant<int, double, std::string>;

template <class... Ts> struct overloaded : Ts... { using Ts::operator()...; };
template <class... Ts> overloaded(Ts...) -> overloaded<Ts...>;

std::string kind_of(const Token& t) {
    return std::visit(overloaded{
        [](int)                { return std::string("int"); },
        [](double)             { return std::string("double"); },
        [](const std::string&) { return std::string("string"); },
    }, t);
}

int sum_parseable(const std::vector<std::string>& inputs) {
    int total = 0;
    for (const auto& s : inputs) {
        if (auto v = to_int(s); v.has_value()) total += *v;
    }
    return total;
}

bool holds_int(const Token& t, int& out) {
    if (const int* p = std::get_if<int>(&t)) {
        out = *p;
        return true;
    }
    return false;
}

}  // namespace curriculum


static void tests() {
    assert(curriculum::to_int("123") == 123);
    assert(curriculum::to_int("0") == 0);
    assert(!curriculum::to_int("1x").has_value());
    assert(!curriculum::to_int("").has_value());
    assert(curriculum::to_int("42").value_or(-1) == 42);

    assert(curriculum::kind_of(curriculum::Token{7}) == "int");
    assert(curriculum::kind_of(curriculum::Token{3.5}) == "double");
    assert(curriculum::kind_of(curriculum::Token{std::string("hi")}) == "string");

    assert(curriculum::sum_parseable({"10", "oops", "32", ""}) == 42);
    assert(curriculum::sum_parseable({"bad"}) == 0);

    int out = -1;
    assert(curriculum::holds_int(curriculum::Token{42}, out));
    assert(out == 42);
    out = -1;
    assert(!curriculum::holds_int(curriculum::Token{3.5}, out));
    assert(out == -1);  // unchanged on mismatch
}

int main() {
    tests();
    std::puts("All tests passed.");
    return 0;
}
