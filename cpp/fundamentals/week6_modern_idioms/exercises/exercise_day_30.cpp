#include <cassert>
#include <cstdio>
#include <optional>
#include <string>
#include <string_view>
#include <variant>
#include <vector>

/*
Exercise - Day 30: std::optional, std::variant, std::any
========================================================

Problem:
    Implement the vocabulary-type helpers in `curriculum`.

    1. to_int(s): parse a run of ASCII digits into an int; return std::nullopt on
       an empty string or any non-digit character.
    2. kind_of(t): given Token = variant<int,double,string>, use std::visit with a
       full overload set (the `overloaded` helper is provided) to return the name
       of the active alternative: "int", "double", or "string".
    3. sum_parseable(inputs): sum only the strings that to_int() accepts; ignore
       the rest.
    4. holds_int(t, out): use std::get_if to peek at the int alternative WITHOUT
       throwing. If present, write it to `out` and return true; else return false.

Quiz:
Q1: When would you return std::optional<T> instead of T with a sentinel?
A1: whenever "no value" is a valid result -- optional makes absence part of the
    type and forces the caller to handle it (no magic -1 / empty string).

Q2: How does std::visit choose which lambda runs?
A2: it dispatches on the variant's currently active alternative; the visitor must
    provide a callable for EVERY alternative (else it fails to compile).

Q3: What does get_if return on a type mismatch?
A3: a null pointer -- it is the non-throwing checked accessor, unlike std::get
    which throws std::bad_variant_access.
*/


namespace curriculum {

// Parse s as a non-negative decimal integer, or nullopt on empty/non-digit.
std::optional<int> to_int(std::string_view s) {
    // TODO(you): reject empty; fold digits; reject any non-digit char.
    (void)s;
    return std::nullopt;
}

// A closed set of "token" alternatives to visit.
using Token = std::variant<int, double, std::string>;

template <class... Ts> struct overloaded : Ts... { using Ts::operator()...; };
template <class... Ts> overloaded(Ts...) -> overloaded<Ts...>;

// Return "int" / "double" / "string" for the active alternative.
std::string kind_of(const Token& t) {
    // TODO(you): return std::visit(overloaded{ ... }, t);
    (void)t;
    return {};
}

// Sum only the inputs that parse as integers.
int sum_parseable(const std::vector<std::string>& inputs) {
    // TODO(you): accumulate to_int(s) where it has a value.
    (void)inputs;
    return 0;
}

// Peek at the int alternative without throwing; write it to out if present.
bool holds_int(const Token& t, int& out) {
    // TODO(you): if (const int* p = std::get_if<int>(&t)) { out = *p; return true; }
    (void)t;
    (void)out;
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
